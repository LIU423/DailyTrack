"""Versioned local planning with explicit, committed activity evidence."""

import json
from collections import defaultdict
from contextlib import closing
from datetime import date, timezone
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, Field, TypeAdapter, model_validator

from . import service, storage
from .contracts import ContractError, OffsetTime, StrictModel, load_json
from .projection import Alias, SnapshotId, approved_modules

MARKER = "DAILYTRACK_ELASTIC_PLANNING_V1"
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DayMode = Literal["work", "rest", "rest_am", "rest_pm"]
TIME = TypeAdapter(OffsetTime)


def calendar_date(value):
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return value


LocalDate = Annotated[str, AfterValidator(calendar_date)]


class ScheduleException(StrictModel):
    start_date: LocalDate
    end_date: LocalDate
    mode: DayMode

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.start_date > self.end_date:
            raise ValueError("schedule exception ends before it starts")
        return self


class Focus(StrictModel):
    delivery_id: SnapshotId
    label: Alias


class PlanRevision(StrictModel):
    date: LocalDate
    revision: int = Field(gt=0, le=2**53 - 1)
    issued_at: OffsetTime
    focus: Focus | None


class Manifest(StrictModel):
    schema_version: Literal[1]
    timezone: str
    weekly: dict[Weekday, DayMode] = Field(default_factory=dict)
    exceptions: list[ScheduleException] = Field(default_factory=list)
    plans: list[PlanRevision] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_history(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("planning requires an IANA timezone") from None
        days = defaultdict(dict)
        for plan in self.plans:
            previous = days[plan.date].setdefault(plan.revision, plan)
            if previous != plan:
                raise ContractError("CONFLICT", "Different plans share a date and revision")
        distinct = []
        for versions in days.values():
            ordered = [versions[number] for number in sorted(versions)]
            if any(first.issued_at >= second.issued_at for first, second in zip(ordered, ordered[1:])):
                raise ValueError("later plan revisions require later issue times")
            distinct.extend(ordered)
        self.plans = distinct
        return self


def load_manifest(raw):
    data = load_json(raw)
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int:
        raise ValueError("planning manifest requires an integer schema_version")
    if data["schema_version"] != 1:
        raise ContractError("UNSUPPORTED_VERSION", "Unsupported planning manifest version")
    return Manifest.model_validate(data)


def focus_reference(plan):
    return f"dailytrack:focus:v1:{plan.date}:{plan.revision}:{plan.focus.delivery_id}"


def configured_manifest(config, config_path):
    """Read the opt-in local manifest; never expose its path or content to Notion."""
    if config.planning_manifest is None:
        return None
    path = Path(config.planning_manifest).expanduser()
    if not path.is_absolute() and config_path is not None:
        path = Path(config_path).resolve().parent / path
    try:
        if not path.is_absolute():
            raise ValueError
        manifest = load_manifest(path.read_text(encoding="utf-8"))
        if manifest.timezone != config.scope.timezone:
            raise ValueError
    except (ContractError, OSError, ValueError):
        raise ContractError("NOTION_PLANNING_UNAVAILABLE", "Approved planning manifest is unavailable or invalid") from None
    return manifest


def apply_manifest(path, candidate):
    """Validate a replacement and preserve all issued revisions for late receipts."""
    current = load_manifest(path.read_text(encoding="utf-8"))
    replacement = load_manifest(candidate.read_text(encoding="utf-8"))
    revisions = {(item.date, item.revision): item for item in replacement.plans}
    if replacement.timezone != current.timezone or any(
        revisions.get((item.date, item.revision)) != item for item in current.plans
    ):
        raise ContractError("CONFLICT", "Preserve the planning timezone and all issued revisions")
    last_revision = {}
    for item in current.plans:
        last_revision[item.date] = item.revision
    prior = {(item.date, item.revision) for item in current.plans}
    if any(
        (item.date, item.revision) not in prior and item.revision <= last_revision.get(item.date, 0)
        for item in replacement.plans
    ):
        raise ContractError("CONFLICT", "New plan revisions must follow the existing history")
    return current, replacement


def validate_inbox_link(manifest, reference, occurred_at, confirmed_at):
    if manifest is None:
        raise ContractError("LOCAL_REJECTED", "Inbox planning links are disabled")
    occurred, confirmed = TIME.validate_python(occurred_at), TIME.validate_python(confirmed_at)
    local_day = occurred.astimezone(ZoneInfo(manifest.timezone)).date().isoformat()
    if occurred <= confirmed and any(
        item.date == local_day and item.focus is not None and item.issued_at <= confirmed
        and focus_reference(item) == reference for item in manifest.plans
    ):
        return
    raise ContractError("LOCAL_REJECTED", "Focus link does not match an issued plan and dated confirmation")


def focus_result(path, plan, reference, cutoff, zone, *, scope=None):
    """Select the latest visible revision of each explicitly linked activity."""
    with closing(storage.connect(path, readonly=True)) as conn:
        conn.execute("BEGIN")
        storage.check_version(conn)
        approved_ids = None
        if scope is not None:
            _, approved_ids = approved_modules(service.read_modules(conn), scope)
        rows = conn.execute("""
            WITH linked AS (
                SELECT DISTINCT event_id FROM activity_revisions
                WHERE json_extract(record, '$.confirmation.reference') = ?
            )
            SELECT r.event_id, r.recorded_at, r.record
            FROM linked JOIN activity_revisions AS r USING (event_id)
            ORDER BY r.event_id, r.revision DESC
        """, (reference,))
        seen = set()
        statuses = set()
        for row in rows:
            if row["event_id"] in seen or TIME.validate_python(row["recorded_at"]) > cutoff:
                continue
            seen.add(row["event_id"])
            record = json.loads(row["record"])
            if approved_ids is not None and record["module_id"] not in approved_ids:
                continue
            confirmation = record["confirmation"]
            if (not confirmation or confirmation["reference"] != reference
                    or record["evidence_status"] not in ("confirmed", "verified")
                    or record["occurred_at"] is None):
                continue
            occurred = TIME.validate_python(record["occurred_at"])
            confirmed = TIME.validate_python(confirmation["confirmed_at"])
            if (occurred <= confirmed <= cutoff and plan.issued_at <= confirmed
                    and occurred.astimezone(zone).date().isoformat() == plan.date):
                statuses.add(record["completion_status"])
    decisions = statuses & {"complete", "incomplete"}
    if len(decisions) == 1:
        return decisions.pop(), []
    return "unknown", ["conflicting_evidence"] if decisions else []


def preview(path, manifest=None, *, day=None, as_of=None, scope=None):
    cutoff = TIME.validate_python(service.now() if as_of is None else as_of).astimezone(timezone.utc)
    zone = ZoneInfo(manifest.timezone) if manifest else ZoneInfo("UTC")
    day = calendar_date(day) if day is not None else cutoff.astimezone(zone).date().isoformat()
    result = {"schema_version": 1, "marker": MARKER, "timezone": zone.key,
              "as_of": cutoff.isoformat().replace("+00:00", "Z"), "date": day,
              "day_mode": None, "plan_revision": None, "focus": None,
              "focus_status": "unknown", "warnings": []}
    if manifest is None:
        return result

    exceptions = {item.mode for item in manifest.exceptions if item.start_date <= day <= item.end_date}
    if len(exceptions) > 1:
        result["warnings"] = ["conflicting_schedule"]
        return result
    weekday = WEEKDAYS[date.fromisoformat(day).weekday()]
    mode = next(iter(exceptions), manifest.weekly.get(weekday, "work"))
    result["day_mode"] = mode
    if mode == "rest":
        result["focus_status"] = "rest"
        return result

    plan = max((item for item in manifest.plans if item.date == day and item.issued_at <= cutoff),
               key=lambda item: item.revision, default=None)
    if plan is None:
        return result
    result["plan_revision"] = plan.revision
    if plan.focus is None:
        result["focus_status"] = "unplanned"
        return result
    reference = focus_reference(plan)
    result["focus"] = {**plan.focus.model_dump(), "evidence_ref": reference}
    if day <= cutoff.astimezone(zone).date().isoformat():
        try:
            result["focus_status"], result["warnings"] = focus_result(path, plan, reference, cutoff, zone, scope=scope)
        except ContractError as exc:
            if exc.code != "NOT_FOUND":
                raise
            result["warnings"] = ["evidence_unavailable"]
    return result
