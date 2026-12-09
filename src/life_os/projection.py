"""Local, whitelisted M10 projection from current M7 facts."""

import hashlib
import json
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import date, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, Field, TypeAdapter, model_validator

from . import analytics, domain, service, storage
from .contracts import ContractError, OffsetTime, StrictModel

MODULES = "Modules"
SUMMARY = "Daily Summary"
WINDOWS = (7, 30)
SUMMARY_IDS = {f"summary:{days}d": days for days in WINDOWS}
BATCH_KEYS = ("snapshot_id", "generated_at", "as_of", "timezone", "schema_version")
COMPLETION_FIELDS = {key: f"completion_{key}_count"
                     for key in (*analytics.ACTIVITY_COMPLETION, "not_applicable")}
EVIDENCE_FIELDS = {key: f"evidence_{key}_count" for key in analytics.EVIDENCE}
UUID_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
UUID4_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
Id = Annotated[str, Field(pattern=f"^{UUID_PATTERN}$")]
RouteKey = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,47}$")]
ModuleSourceId = Annotated[str, Field(pattern=f"^module:{UUID4_PATTERN}$")]
SnapshotId = Annotated[str, Field(pattern=f"^{UUID4_PATTERN}$")]
MAX_SAFE_INTEGER = 2**53 - 1
SafeCount = Annotated[int, Field(ge=0, le=MAX_SAFE_INTEGER)]
TIME = TypeAdapter(OffsetTime)


def nonblank_alias(value):
    if not value.strip() or any(ord(char) < 32 for char in value):
        raise ValueError("alias must be nonblank plain text")
    return value


Alias = Annotated[str, Field(min_length=1, max_length=60), AfterValidator(nonblank_alias)]
IsoWeekday = Literal[1, 2, 3, 4, 5, 6, 7]
CalendarDate = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]


def valid_calendar_date(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("schedule effective_from must be a valid YYYY-MM-DD date") from None
    if parsed.isoformat() != value:
        raise ValueError("schedule effective_from must be a valid YYYY-MM-DD date")
    return value


ValidCalendarDate = Annotated[CalendarDate, AfterValidator(valid_calendar_date)]


class ScheduleRule(StrictModel):
    effective_from: ValidCalendarDate
    weekdays: list[IsoWeekday] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_sorted_weekdays(self):
        if len(self.weekdays) != len(set(self.weekdays)):
            raise ValueError("schedule weekdays must not contain duplicates")
        self.weekdays = sorted(self.weekdays)
        return self


def serialize_schedule(schedule):
    """Return a JSON-ready schedule spec, or None when no schedule source exists."""
    if schedule is None:
        return None
    if isinstance(schedule, list):
        ordered = sorted(schedule, key=lambda r: r.effective_from)
        if len(ordered) == 1:
            rule = ordered[0]
            return {"effective_from": rule.effective_from, "weekdays": list(rule.weekdays)}
        return [{"effective_from": r.effective_from, "weekdays": list(r.weekdays)} for r in ordered]
    return {"effective_from": schedule.effective_from, "weekdays": list(schedule.weekdays)}


def extract_schedules(config):
    """Return {module_id: serialized_schedule} for modules with an explicit schedule."""
    schedules = {}
    for mid, entry in config.scope.directory.items():
        if entry.schedule is not None:
            schedules[mid] = serialize_schedule(entry.schedule)
    return schedules or None


class DirectoryEntry(StrictModel):
    source_id: ModuleSourceId
    alias: Alias | None
    schedule: ScheduleRule | list[ScheduleRule] | None = None

    @model_validator(mode="after")
    def unique_schedule_dates(self):
        if isinstance(self.schedule, list):
            if not self.schedule:
                raise ValueError("schedule rule list must not be empty")
            dates = [rule.effective_from for rule in self.schedule]
            if len(dates) != len(set(dates)):
                raise ValueError("schedule rules must have distinct effective_from dates")
            self.schedule = sorted(self.schedule, key=lambda rule: rule.effective_from)
        return self


class Scope(StrictModel):
    timezone: str = Field(min_length=1)
    summary_approved: bool
    summary_module_ids: list[Id]
    directory: dict[Id, DirectoryEntry]
    sensitive_branch_ids: list[Id]
    sensitive_history_ids: list[Id]

    @model_validator(mode="after")
    def unique_mapping(self):
        ids = [entry.source_id for entry in self.directory.values()]
        if len(ids) != len(set(ids)) or set(ids) & {f"module:{mid}" for mid in self.directory}:
            raise ValueError("directory source IDs must be unique and independent of local module IDs")
        return self


class Destination(StrictModel):
    modules_data_source_id: Id
    summary_data_source_id: Id
    dashboard_page_id: Id | None = None
    widget_state_page_id: Id | None = None
    advice_data_source_id: Id | None = None
    widget_embed_url: str | None = Field(default=None, max_length=512)
    dashboard_cover: bool = False

    @model_validator(mode="after")
    def separate_sources(self):
        ids = [self.modules_data_source_id, self.summary_data_source_id]
        for extra in (self.dashboard_page_id, self.widget_state_page_id, self.advice_data_source_id):
            if extra is not None:
                ids.append(extra)
        if len(ids) != len(set(ids)):
            raise ValueError("outbound destinations must be distinct")
        if self.widget_embed_url is not None:
            if (not self.widget_embed_url.startswith("https://")
                    or any(ch.isspace() for ch in self.widget_embed_url)):
                raise ValueError("widget_embed_url must be a compact https:// URL")
        return self

    def data_source(self, table):
        return {MODULES: self.modules_data_source_id, SUMMARY: self.summary_data_source_id}[table]


class InboxRoute(StrictModel):
    module_id: Id
    event_type_id: Id
    definition_revision: int = Field(gt=0, le=2**63 - 1)
    confirmer_alias: Alias
    timezone: str
    enabled: bool
    label: Alias | None = None

    @model_validator(mode="after")
    def valid_timezone(self):
        try:
            ZoneInfo(self.timezone)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("Inbox route requires an IANA time zone") from None
        return self


class InboxApproval(StrictModel):
    data_source_id: Id
    routes: dict[RouteKey, InboxRoute]
    auto_promote: bool = False
    fallback_route: RouteKey | None = None
    confirmer_alias: Alias | None = None


ClockTime = Annotated[str, Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
WorkflowSlot = Literal["development", "english", "exercise", "voice"]


class WorkflowSettings(StrictModel):
    morning_at: ClockTime | None = None
    evening_at: ClockTime | None = None
    main_routes: dict[WorkflowSlot, RouteKey] = Field(default_factory=dict)
    optional_routes: list[RouteKey] = Field(default_factory=list)


class Config(StrictModel):
    scope: Scope
    live_enabled: bool = False
    destination: Destination | None = None
    inbox: InboxApproval | None = None
    workflow: WorkflowSettings = Field(default_factory=WorkflowSettings)
    planning_manifest: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def separate_inbox(self):
        if self.inbox and self.destination and self.inbox.data_source_id in {
            self.destination.modules_data_source_id, self.destination.summary_data_source_id,
            self.destination.dashboard_page_id, self.destination.widget_state_page_id,
            self.destination.advice_data_source_id,
        }:
            raise ValueError("Inbox and outbound destinations must be distinct")
        return self


def timestamp(value):
    instant = TIME.validate_python(value, strict=True)
    if instant.utcoffset().total_seconds() % 60:
        raise ValueError("timestamp requires a whole-minute offset")
    return instant.astimezone(timezone.utc)


def milliseconds(instant):
    return instant.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def exact_milliseconds(value):
    instant = TIME.validate_python(value, strict=True)
    if instant.utcoffset().total_seconds() or instant.microsecond % 1000:
        raise ValueError("expected a UTC timestamp with millisecond precision")
    return milliseconds(instant)


def minutes(instant):
    return milliseconds(instant.astimezone(timezone.utc).replace(second=0, microsecond=0))


def exact_minutes(value):
    instant = TIME.validate_python(value, strict=True)
    if instant.utcoffset().total_seconds() or instant.second or instant.microsecond:
        raise ValueError("expected a UTC timestamp aligned to a minute")
    return milliseconds(instant)


class CommonRow(StrictModel):
    source_system: str
    schema_version: SafeCount
    snapshot_id: SnapshotId
    generated_at: str
    sync_status: str

    @model_validator(mode="after")
    def protocol_values(self):
        if (self.source_system, self.schema_version, self.sync_status) != ("local_sqlite", 1, "published"):
            raise ValueError("invalid projection protocol")
        self.generated_at = exact_minutes(self.generated_at)
        return self


class ModuleRow(CommonRow):
    title: Alias
    source_id: ModuleSourceId
    entity_type: str
    module_state: str
    evidence_status: str
    parent_source_id: ModuleSourceId | None
    parent: list[Id] = Field(max_length=1)

    @model_validator(mode="after")
    def module_values(self):
        if (self.entity_type != "module" or self.evidence_status != "not_applicable"
                or self.module_state not in ("active", "disabled", "archived")
                or self.parent_source_id == self.source_id):
            raise ValueError("invalid module row")
        return self


class SummaryRow(CommonRow):
    title: str
    source_id: str
    entity_type: str
    window_days: SafeCount
    timezone: str
    window_start: str
    as_of: str
    activity_count: SafeCount
    completion_complete_count: SafeCount
    completion_partial_count: SafeCount
    completion_incomplete_count: SafeCount
    completion_unknown_count: SafeCount
    completion_not_applicable_count: SafeCount
    evidence_unknown_count: SafeCount
    evidence_unverified_count: SafeCount
    evidence_confirmed_count: SafeCount
    evidence_verified_count: SafeCount
    closed_duration_status: str
    closed_minutes: int | float | None

    @model_validator(mode="after")
    def summary_values(self):
        if (self.entity_type != "daily_summary" or SUMMARY_IDS.get(self.source_id) != self.window_days
                or self.title != f"{self.window_days} 日摘要"):
            raise ValueError("invalid summary identity")
        self.as_of = exact_minutes(self.as_of)
        self.window_start = exact_minutes(self.window_start)
        _, _, start, end, warnings = analytics.make_window(self.window_days, self.timezone, self.as_of)
        if warnings or end > timestamp(self.generated_at) or self.window_start != milliseconds(start):
            raise ValueError("invalid summary window")
        for fields in (COMPLETION_FIELDS, EVIDENCE_FIELDS):
            if sum(getattr(self, key) for key in fields.values()) != self.activity_count:
                raise ValueError("invalid activity count")
        if self.closed_duration_status == "data" and self.closed_minutes is not None:
            amount = Decimal(str(self.closed_minutes))
            if amount.is_finite() and 0 <= amount <= MAX_SAFE_INTEGER and amount.as_tuple().exponent >= -2:
                return self
        if self.closed_duration_status == "no_data" and self.closed_minutes is None:
            return self
        raise ValueError("invalid closed duration")


ROW_TYPES = {MODULES: ModuleRow, SUMMARY: SummaryRow}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


@dataclass(frozen=True)
class Projection:
    payload: bytes
    summary_scope: str
    as_of: str
    generated_at: str
    snapshot_id: str
    daily_7d: bytes = b"[]"
    matrix_30d: bytes = b"{}"

    def preview(self):
        return json.loads(self.payload)

    def daily_preview(self):
        return json.loads(self.daily_7d)

    def matrix_preview(self):
        return json.loads(self.matrix_30d)


@dataclass(frozen=True)
class Snapshot:
    scope: Scope
    modules: dict
    directory: dict[str, DirectoryEntry]
    summary_ids: set[str]
    facts: dict


def fingerprint(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def sensitive_modules(modules, scope):
    children = defaultdict(list)
    for mid, module in modules.items():
        children[module["parent_id"]].append(mid)
    excluded = set(scope.sensitive_branch_ids)
    pending = list(excluded)
    while pending:
        for mid in children[pending.pop()]:
            if mid not in excluded:
                excluded.add(mid)
                pending.append(mid)
    excluded.update(scope.sensitive_history_ids)
    return excluded


def active_routes(inbox, scope, modules):
    excluded = (sensitive_modules(modules, scope) if modules is not None
                else set(scope.sensitive_branch_ids) | set(scope.sensitive_history_ids))
    for key, route in sorted(inbox.routes.items()):
        mid = route.module_id
        if not route.enabled or mid in excluded:
            continue
        if modules is not None and (mid not in modules or domain.effective_state(modules, mid) != "active"):
            continue
        entry = scope.directory.get(mid)
        yield key, route, route.label or (entry.alias if entry and entry.alias else key)


def approved_modules(modules, scope):
    requested = (set(scope.directory) | set(scope.summary_module_ids)
                 | set(scope.sensitive_branch_ids) | set(scope.sensitive_history_ids))
    if requested - modules.keys():
        raise ContractError("VALIDATION_ERROR", "Projection scope contains an unknown local module")
    excluded = sensitive_modules(modules, scope)
    directory = {mid: entry for mid, entry in scope.directory.items()
                 if entry.alias is not None and mid not in excluded}
    summary_ids = set(scope.summary_module_ids) - excluded if scope.summary_approved else set()
    return directory, summary_ids


def read_snapshot(path, scope):
    scope = Scope.model_validate(scope)
    with closing(storage.connect(path, readonly=True)) as conn:
        conn.execute("BEGIN")
        storage.check_version(conn)
        modules = service.read_modules(conn)
        directory, summary_ids = approved_modules(modules, scope)
        if set(modules) & {entry.source_id.removeprefix("module:") for entry in directory.values()}:
            raise ContractError("VALIDATION_ERROR", "Projection source ID overlaps a local module ID")
        facts = {kind: analytics.latest_records(conn, kind, module_ids=summary_ids)
                 for kind in ("activities", "sessions")} if summary_ids else {}
    return Snapshot(scope, modules, directory, summary_ids, facts)


def export_projection(path, scope, as_of=None, *, generated_at=None, snapshot_id=None, inbox=None):
    """Produce only protocol fields. Parent page IDs are resolved by the adapter."""
    return render_projection(read_snapshot(path, scope), as_of, generated_at=generated_at,
                             snapshot_id=snapshot_id, inbox=inbox)


def render_projection(snapshot, as_of, *, generated_at=None, snapshot_id=None, inbox=None):
    scope, directory, summary_ids = snapshot.scope, snapshot.directory, snapshot.summary_ids
    generated_at = minutes(timestamp(service.now() if generated_at is None else generated_at))
    cutoff = generated_at if as_of is None else minutes(timestamp(as_of))
    if timestamp(cutoff) > timestamp(generated_at):
        raise ContractError("VALIDATION_ERROR", "Projection cutoff must not exceed generation time")
    common = {"schema_version": 1, "source_system": "local_sqlite", "sync_status": "published",
              "snapshot_id": str(uuid4()) if snapshot_id is None else snapshot_id,
              "generated_at": generated_at}
    windows = [analytics.make_window(days, scope.timezone, cutoff) for days in WINDOWS]
    if any(parameters[-1] for parameters in windows):
        raise ContractError("VALIDATION_ERROR", "Projection requires an available approved IANA timezone")
    if summary_ids and any(start.second for _, _, start, _, _ in windows):
        raise ContractError("VALIDATION_ERROR", "Projection requires window starts aligned to UTC minutes")

    catalog = []
    for mid, entry in sorted(directory.items(), key=lambda item: item[1].source_id):
        module = snapshot.modules[mid]
        parent = directory.get(module["parent_id"])
        catalog.append(ModuleRow.model_validate({
            **common, "entity_type": "module", "title": entry.alias, "source_id": entry.source_id,
            "module_state": module["state"], "evidence_status": "not_applicable",
            "parent_source_id": parent.source_id if parent else None, "parent": [],
        }).model_dump())

    # Precompute approved subtree membership inside (directory ∩ summary_ids) for partial rollup
    by_sid = {row["source_id"]: row for row in catalog}
    sid_to_mid = {entry.source_id: mid for mid, entry in directory.items()}
    children_map = defaultdict(list)
    roots_list = []
    for row in catalog:
        p_sid = row["parent_source_id"]
        if p_sid and p_sid in by_sid and p_sid != row["source_id"]:
            children_map[p_sid].append(row)
        else:
            roots_list.append(row)
    order_key = lambda row: (
        analytics.utc(snapshot.modules[sid_to_mid[row["source_id"]]]["created_at"]),
        row["title"],
        row["source_id"],
    )
    roots_list.sort(key=order_key)
    for items in children_map.values():
        items.sort(key=order_key)

    approved_subtree = {}

    def collect_subtree(sid, seen=None):
        seen = set() if seen is None else seen
        if sid in seen:
            return []
        seen.add(sid)
        mid = sid_to_mid[sid]
        members = [mid] if mid in summary_ids else []
        for child in children_map.get(sid, ()):
            members.extend(collect_subtree(child["source_id"], seen))
        approved_subtree[mid] = members
        return members

    for root_node in roots_list:
        collect_subtree(root_node["source_id"])

    rollup_mids = {sid_to_mid[node["source_id"]] for node in roots_list}
    rollup_mids.update(sid_to_mid[sid] for sid, children in children_map.items() if children)

    summaries = []
    daily_7d = []
    daily_30d_map = {}
    mod_days_30d = defaultdict(dict)
    summary_compact = {}
    earliest_occ_by_mid = {}
    zone = ZoneInfo(scope.timezone)
    if summary_ids:
        activities, activity_revisions = snapshot.facts["activities"]
        sessions, session_revisions = snapshot.facts["sessions"]
        for rec in activities:
            occ = rec.get("occurred_at")
            if occ:
                rec_day = analytics.utc(occ).astimezone(zone).date().isoformat()
                mid_rec = rec["module_id"]
                if mid_rec not in earliest_occ_by_mid or rec_day < earliest_occ_by_mid[mid_rec]:
                    earliest_occ_by_mid[mid_rec] = rec_day
        for window, calendar, start, end, _ in windows:
            acts = analytics.activities(activities, sum(activity_revisions.values()), analytics.EVIDENCE,
                                        start, end, calendar, window)
            timing = analytics.sessions(sessions, sum(session_revisions.values()), analytics.EVIDENCE,
                                        start, end, window)
            days = window["days"]
            _, included_acts = analytics.select(activities, sum(activity_revisions.values()), analytics.EVIDENCE,
                                                start, end, time_key="occurred_at")
            by_day = defaultdict(list)
            for record in included_acts:
                day_key = calendar.local(analytics.utc(record["occurred_at"])).date().isoformat()
                by_day[day_key].append(record)
            if days == 7:
                for day_meta, day_timing in zip(window["dates"], timing["daily"], strict=True):
                    day_records = by_day[day_meta["date"]]
                    comp = analytics.completion(day_records, analytics.ACTIVITY_COMPLETION)
                    daily_7d.append({
                        "date": day_meta["date"],
                        "incomplete": day_meta["incomplete"],
                        "activity_count": len(day_records),
                        "complete": comp["complete"],
                        "partial": comp["partial"],
                        "incomplete_count": comp["incomplete"],
                        "unknown": comp["unknown"],
                        "not_applicable": comp["not_applicable"],
                        "closed_status": day_timing["closed_status"],
                        "closed_microseconds": day_timing["closed_microseconds"],
                        "closed_minutes": (float(day_timing["closed_minutes"])
                                           if day_timing["closed_status"] == "data" else None),
                    })
            if days == 30:
                for day_meta, day_timing in zip(window["dates"], timing["daily"], strict=True):
                    dkey = day_meta["date"]
                    day_records = by_day[dkey]
                    comp = analytics.completion(day_records, analytics.ACTIVITY_COMPLETION)
                    dmin = float(day_timing["closed_minutes"]) if day_timing["closed_status"] == "data" else None
                    if day_records or dmin is not None:
                        daily_30d_map[dkey] = {
                            "c": comp["complete"],
                            "p": comp["partial"],
                            "i": comp["incomplete"],
                            "u": comp["unknown"],
                            "n": comp["not_applicable"],
                            "min": dmin,
                        }
                    by_mod = defaultdict(list)
                    for rec in day_records:
                        by_mod[rec["module_id"]].append(rec)
                    for mid in directory:
                        if mid not in summary_ids:
                            continue
                        sub_ids = approved_subtree.get(mid, (mid,))
                        statuses = [r.get("completion_status") for smid in sub_ids for r in by_mod.get(smid, ())]
                        if not statuses:
                            continue
                        has_c = "complete" in statuses
                        has_p = "partial" in statuses
                        has_i = "incomplete" in statuses
                        # Root and parent cells summarize daily progress, not unanimity.
                        if has_c and mid in rollup_mids:
                            code = "c"
                        elif has_p or (has_c and has_i):
                            code = "p"
                        elif has_c:
                            code = "c"
                        elif has_i:
                            code = "i"
                        elif all(s is None for s in statuses):
                            code = "n"
                        else:
                            # Keep explicit unknown distinct from a date without a record.
                            code = "u"
                        if code is not None:
                            mod_days_30d[mid][dkey] = code
            row_dict = SummaryRow.model_validate({
                **common, "entity_type": "daily_summary", "title": f"{days} 日摘要",
                "source_id": f"summary:{days}d", "window_days": days, "timezone": scope.timezone,
                "window_start": milliseconds(start), "as_of": cutoff, "activity_count": acts["record_count"],
                **{field: acts["completion_counts"][key] for key, field in COMPLETION_FIELDS.items()},
                **{field: acts["coverage"]["included_evidence_counts"][key] for key, field in EVIDENCE_FIELDS.items()},
                "closed_duration_status": timing["closed_status"],
                "closed_minutes": float(timing["closed_minutes"]) if timing["closed_status"] == "data" else None,
            }).model_dump()
            summaries.append(row_dict)
            summary_compact[days] = {
                "activity": row_dict["activity_count"],
                "c": row_dict["completion_complete_count"],
                "p": row_dict["completion_partial_count"],
                "i": row_dict["completion_incomplete_count"],
                "u": row_dict["completion_unknown_count"],
                "n": row_dict["completion_not_applicable_count"],
                "min": row_dict["closed_minutes"],
            }

    route_map, mod_route_key = {}, {}
    if inbox is not None:
        for key, route, alias in active_routes(inbox, scope, snapshot.modules):
            route_map[key] = alias
            mod_route_key.setdefault(route.module_id, key)

    # Build ordered sanitized 30-day matrix snapshot.
    ordered_matrix_mods = []
    seen_sids = set()

    def walk_matrix(node, depth):
        sid = node["source_id"]
        if sid in seen_sids:
            return
        seen_sids.add(sid)
        mid = sid_to_mid[sid]
        created_day = analytics.utc(snapshot.modules[mid]["created_at"]).astimezone(zone).date().isoformat()
        candidates = [created_day]
        if mid in summary_ids:
            for smid in approved_subtree.get(mid, (mid,)):
                if smid in earliest_occ_by_mid:
                    candidates.append(earliest_occ_by_mid[smid])
        sched = serialize_schedule(directory[mid].schedule)
        ordered_matrix_mods.append({
            "source_id": sid,
            "title": node["title"],
            "depth": depth,
            "state": node["module_state"],
            "since": min(candidates),
            **({"schedule": sched} if sched is not None else {}),
            "days": dict(sorted(mod_days_30d.get(mid, {}).items())) if mid in summary_ids else {},
            **({"route_key": mod_route_key.get(mid)} if inbox is not None else {}),
        })
        for child in children_map.get(sid, ()):
            walk_matrix(child, depth + 1)

    for root_node in roots_list:
        walk_matrix(root_node, 0)

    matrix_30d = {
        "marker": "DAILYTRACK_WIDGET_SNAPSHOT_V1",
        "schema_version": 1,
        "timezone": scope.timezone,
        "as_of": cutoff,
        "summary_7d": summary_compact.get(7, {"activity": 0, "c": 0, "p": 0, "i": 0, "u": 0, "n": 0, "min": None}),
        "summary_30d": summary_compact.get(30, {"activity": 0, "c": 0, "p": 0, "i": 0, "u": 0, "n": 0, "min": None}),
        "daily": dict(sorted(daily_30d_map.items())),
        "modules": ordered_matrix_mods,
    }
    if inbox is not None:
        matrix_30d["route_map"] = dict(sorted(route_map.items()))

    return Projection(canonical({MODULES: catalog, SUMMARY: summaries}),
                      fingerprint([scope.timezone, sorted(summary_ids)]), cutoff, generated_at, common["snapshot_id"],
                      canonical(daily_7d), canonical(matrix_30d))
