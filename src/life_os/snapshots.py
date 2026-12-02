"""Strict stored-fact validation for local snapshots; never replay commands."""

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, create_model

from . import contracts as c
from .domain import (instant, session_duration, session_transition, validate_activity,
                     validate_evidence, validate_metric)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def require(condition, message="Invalid snapshot relationship"):
    if not condition:
        raise c.ContractError("VALIDATION_ERROR", message)


# Format-owned names only. Imported strings are never interpolated into SQL.
SPECS = {
    "modules": ("id", "id parent_id? name state created_at"),
    "module_config_revisions": ("module_id revision", "module_id revision config created_at"),
    "activity_revisions": ("event_id revision", "event_id revision previous_revision? module_id definition_revision record recorded_at"),
    "metric_revisions": ("observation_id revision", "observation_id revision previous_revision? module_id definition_revision event_id? event_revision? record recorded_at"),
    "tasks": ("task_id", "task_id module_id"),
    "task_revisions": ("task_id revision", "task_id revision previous_revision? module_id workflow_status completion_status defaults_revision? record recorded_at"),
    "milestone_revisions": ("milestone_id revision", "milestone_id revision previous_revision? module_id workflow_status completion_status record recorded_at"),
    "milestone_task_links": ("milestone_id revision task_id", "milestone_id revision module_id task_id"),
    "sessions": ("session_id", "session_id module_id workflow_status"),
    "session_revisions": ("session_id revision", "session_id revision previous_revision? module_id task_id? workflow_status record recorded_at"),
    "session_intervals": ("session_id revision position", "session_id revision position start_at end_at? record"),
    "outcome_revisions": ("outcome_id revision", "outcome_id revision previous_revision? module_id completion_status record recorded_at"),
    "outcome_links": ("outcome_id revision", "outcome_id revision module_id task_id? task_revision? session_id? session_revision? milestone_id? milestone_revision?"),
    "receipts": ("command_id", "command_id fingerprint response recorded_at"),
}
JSON_COLUMNS = {"config", "record", "response"}
INTEGER_COLUMNS = {"revision", "previous_revision", "definition_revision", "defaults_revision", "event_revision",
                   "task_revision", "session_revision", "milestone_revision", "position"}
COLUMNS = {table: [col.rstrip("?") for col in spec[1].split()] for table, spec in SPECS.items()}
KEYS = {table: spec[0].split() for table, spec in SPECS.items()}


def row_model(table):
    fields = {}
    for col in SPECS[table][1].split():
        name = col.rstrip("?")
        value_type = dict if name in JSON_COLUMNS else int if name in INTEGER_COLUMNS else str
        fields[name] = (value_type | None if col.endswith("?") else value_type, ...)
    return create_model(table + "Row", __base__=c.StrictModel, **fields)


ROW_MODELS = {table: row_model(table) for table in SPECS}


class Metadata(c.StrictModel):
    schema_version: Literal[1]
    module_id: UUID
    revision: int = Field(gt=0)
    previous_revision: int | None = Field(gt=0)
    command_id: UUID
    provenance: c.Provenance
    recorded_at: c.OffsetTime


class Activity(c.ActivityContent, Metadata):
    event_id: UUID
    event_type_id: UUID
    definition_revision: int = Field(gt=0)
    occurred_offset: str | None
    correction_reason: c.Nonblank | None


class Metric(c.MetricContent, Metadata):
    observation_id: UUID
    metric_id: UUID
    definition_revision: int = Field(gt=0)
    occurred_offset: str | None
    correction_reason: c.Nonblank | None


class Task(c.IntentionContent, Metadata):
    task_id: UUID
    title: c.Title
    planned_duration_minutes: int | None = Field(gt=0)
    defaults_revision: int | None = Field(gt=0)
    created_at: c.OffsetTime
    update_reason: c.Nonblank | None


class Milestone(c.MilestoneContent, Metadata):
    milestone_id: UUID
    created_at: c.OffsetTime
    update_reason: c.Nonblank | None


class Point(c.StrictModel):
    at: c.OffsetTime
    offset: str
    source_timezone: c.Nonblank | None


class Interval(c.StrictModel):
    start: Point
    end: Point | None


class Session(c.SessionMetadata, c.EvidenceContent, Metadata):
    session_id: UUID
    created_at: c.OffsetTime
    update_reason: c.Nonblank | None
    workflow_status: Literal["running", "paused", "ended", "cancelled"]
    intervals: list[Interval] = Field(min_length=1)
    last_action: Point
    closed_duration_microseconds: int = Field(ge=0)
    has_open_interval: bool


class Outcome(c.OutcomeContent, Metadata):
    outcome_id: UUID
    created_at: c.OffsetTime
    correction_reason: c.Nonblank | None


RECORD_MODELS = {"activity": Activity, "metric": Metric, "task": Task, "milestone": Milestone,
                 "session": Session, "outcome": Outcome}
CONTENT = {
    "activity": "occurred_at occurred_offset source_timezone fields completion_status",
    "metric": "occurred_at occurred_offset source_timezone value unit event_id event_revision",
    "task": "title due_at planned_duration_minutes workflow_status completion_status",
    "milestone": "title due_at task_ids workflow_status completion_status",
    "session": "title task_id planned_duration_minutes workflow_status intervals last_action closed_duration_microseconds has_open_interval",
    "outcome": "statement completion_status task_id task_revision session_id session_revision milestone_id milestone_revision",
}
IDS = {"activity": "event_id", "metric": "observation_id", **{k: k + "_id" for k in ("task", "milestone", "session", "outcome")}}


def parse_model(model, value):
    require(isinstance(value, dict), "Expected a snapshot object")
    # Stored snapshots always carry every field, even where command input has defaults.
    require(set(value) == set(model.model_fields), "Missing or unknown snapshot fields")
    if "schema_version" in value:
        require(type(value["schema_version"]) is int, "Invalid record version")
    parsed = model.model_validate_json(canonical(value))
    complete_fields(parsed, value)
    return parsed


def complete_fields(parsed, value):
    if isinstance(parsed, BaseModel):
        require(type(value) is dict and set(value) == set(type(parsed).model_fields), "Missing or unknown nested fields")
        for key in value:
            complete_fields(getattr(parsed, key), value[key])
    elif isinstance(parsed, list):
        for child, raw in zip(parsed, value):
            complete_fields(child, raw)
    elif isinstance(parsed, UUID):
        uuid(value)
    elif isinstance(parsed, datetime):
        utc(value)


def uuid(value):
    require(type(value) is str and str(UUID(value)) == value, "Invalid canonical UUID")


def utc(value):
    require(type(value) is str and bool(re.match(r"^\d{4}-\d{2}-\d{2}T", value)), "Invalid stored UTC time")
    parsed = datetime.fromisoformat(value)
    require(parsed.utcoffset() == timedelta(0), "Stored time must be UTC")
    return parsed


def offset(value, at):
    require(type(value) is str and bool(re.fullmatch(r"[+-]\d{2}:\d{2}", value)), "Invalid original offset")
    hours, minutes = map(int, value[1:].split(":"))
    require(hours < 24 and minutes < 60, "Invalid original offset")
    delta = timedelta(hours=hours, minutes=minutes) * (1 if value[0] == "+" else -1)
    utc(at).astimezone(timezone(delta))  # Also rejects unrepresentable local endpoints.


def point(value):
    parse_model(Point, value)
    offset(value["offset"], value["at"])


def validate_session(record, previous):
    intervals = record["intervals"]
    point(record["last_action"])
    previous_end = None
    for index, interval in enumerate(intervals):
        parse_model(Interval, interval)
        point(interval["start"])
        start = instant(interval["start"])
        require(previous_end is None or start >= previous_end, "Unordered or overlapping intervals")
        if interval["end"] is None:
            require(index == len(intervals) - 1 and record["workflow_status"] == "running", "Illegal open interval")
        else:
            point(interval["end"])
            previous_end = instant(interval["end"])
            require(previous_end >= start, "Negative interval")
    running = record["workflow_status"] == "running"
    require((intervals[-1]["end"] is None) == running and record["has_open_interval"] == running, "Open interval/state mismatch")
    require(record["closed_duration_microseconds"] == session_duration(intervals), "Stored duration mismatch")
    last = intervals[-1]["start"] if running else intervals[-1]["end"]
    require(instant(record["last_action"]) >= instant(last), "Action precedes interval boundary")
    if running or record["workflow_status"] == "paused":
        require(canonical(last) == canonical(record["last_action"]), "Active action/endpoint mismatch")
    if previous is None:
        require(record["workflow_status"] != "paused", "Initial session cannot be paused")
        require(not running or len(intervals) == 1, "Initial running session must start one interval")
        return
    metadata = ("title", "task_id", "planned_duration_minutes")
    time_fields = ("workflow_status", "intervals", "last_action")
    if all(canonical(record[k]) == canonical(previous[k]) for k in time_fields):
        return  # Metadata update (including explicit unchanged-content re-verification).
    require(all(canonical(record[k]) == canonical(previous[k]) for k in metadata), "Time action changed session metadata")
    if previous["workflow_status"] in ("ended", "cancelled"):
        require(record["workflow_status"] == previous["workflow_status"], "Terminal session cannot reopen")
        return  # Explicit terminal time correction.
    operation = {"running": "resume", "paused": "pause", "ended": "end", "cancelled": "cancel"}[record["workflow_status"]]
    state, expected = session_transition(previous, operation, record["last_action"])
    require(state == record["workflow_status"] and canonical(expected) == canonical(intervals), "Invalid session transition facts")


def index_rows(rows, table):
    return {tuple(row[k] for k in KEYS[table]): row for row in rows[table]}


def validate_rows(rows):
    """Validate JSON/index/identity semantics; trusted SQLite checks the remaining FKs."""
    require(set(rows) == set(SPECS), "Unknown or missing snapshot tables")
    for table in SPECS:
        seen = set()
        for row in rows[table]:
            parse_model(ROW_MODELS[table], row)
            for key, value in row.items():
                if value is not None and (key == "id" or key.endswith("_id")):
                    uuid(value)
                if value is not None and key in ("created_at", "recorded_at", "start_at", "end_at"):
                    utc(value)
            key = tuple(row[k] for k in KEYS[table])
            require(key not in seen, "Duplicate snapshot primary key")
            seen.add(key)
    modules = {r["id"]: r for r in rows["modules"]}
    for module in modules.values():
        parse_model(c.Named, {"name": module["name"]})
        require(module["state"] in ("active", "disabled", "archived"), "Invalid module state")
        visited, ancestor = set(), module["id"]
        while ancestor is not None:
            require(ancestor in modules and ancestor not in visited, "Missing module parent or tree cycle")
            visited.add(ancestor)
            ancestor = modules[ancestor]["parent_id"]
    configs = index_rows(rows, "module_config_revisions")
    for (module_id, revision), row in sorted(configs.items()):
        parse_model(c.ModuleConfig, row["config"])
        require(revision > 0 and (revision == 1 or (module_id, revision - 1) in configs), "Missing configuration predecessor")
    records, commands = {}, set()
    for kind, model in RECORD_MODELS.items():
        table, id_key = kind + "_revisions", IDS[kind]
        by_key = index_rows(rows, table)
        records[kind] = by_key
        for key, row in sorted(by_key.items()):
            record = row["record"]
            payload = parse_model(model, record)
            require(type(record["schema_version"]) is int and record["schema_version"] == 1, "Invalid record version")
            for column in COLUMNS[table]:
                if column != "record":
                    require(canonical(row[column]) == canonical(record[column]), "Record/index mismatch")
            for column, value in record.items():
                if value is not None and (column.endswith("_id") or column == "command_id"):
                    uuid(value)
                if value is not None and column in ("recorded_at", "created_at", "occurred_at", "due_at"):
                    utc(value)
            require(record["command_id"] not in commands, "Command reused by multiple revisions")
            commands.add(record["command_id"])
            revision = record["revision"]
            previous_row = by_key.get((record[id_key], revision - 1))
            previous = previous_row["record"] if previous_row else None
            require((revision == 1 and record["previous_revision"] is None) or
                    (revision > 1 and previous is not None and record["previous_revision"] == revision - 1), "Broken revision chain")
            reason_key = "update_reason" if kind in ("task", "milestone", "session") else "correction_reason"
            require((record[reason_key] is None) == (revision == 1), "Invalid revision reason")
            fixed = ["module_id"]
            if kind in ("activity", "metric"):
                fixed += ["event_type_id" if kind == "activity" else "metric_id", "definition_revision"]
                require((record["occurred_at"] is None) == (record["occurred_offset"] is None), "Occurrence offset mismatch")
                if record["occurred_at"] is not None:
                    offset(record["occurred_offset"], record["occurred_at"])
            else:
                fixed += ["created_at"]
                require(previous is not None or record["created_at"] == record["recorded_at"], "Invalid creation time")
            if kind == "task":
                fixed += ["defaults_revision"]
                if record["defaults_revision"] is not None:
                    config = configs.get((record["module_id"], record["defaults_revision"]))
                    require(config is not None and config["config"]["task_defaults"] is not None, "Missing task defaults")
            if previous is not None:
                require(all(canonical(record[k]) == canonical(previous[k]) for k in fixed), "Changed stable record identity")
            # Evidence-change semantics must remain identical to M1–M5 service
            # rules (a number definition permits equal int/float values).
            # Canonical, type-sensitive equality still governs import conflicts.
            changed = previous is not None and any(record[k] != previous[k] for k in CONTENT[kind].split())
            validate_evidence(payload, payload.provenance, revision, changed=changed, correction=previous is not None)
            if kind in ("activity", "metric"):
                config = configs.get((record["module_id"], record["definition_revision"]))
                require(config is not None, "Missing pinned configuration")
                definition_key, definitions = ("event_type_id", "event_types") if kind == "activity" else ("metric_id", "metrics")
                definition = next((d for d in config["config"][definitions] if d["id"] == record[definition_key]), None)
                require(definition is not None, "Missing pinned definition")
                if kind == "activity":
                    validate_activity(record["fields"], definition)
                else:
                    validate_metric(record["value"], record["unit"], definition)
            if kind == "milestone":
                require(record["task_ids"] == sorted(record["task_ids"]), "Noncanonical task membership")
            if kind == "session":
                validate_session(record, previous)
    for kind, table in (("task", "tasks"), ("session", "sessions")):
        identity = index_rows(rows, table)
        require({k[0] for k in records[kind]} == {k[0] for k in identity}, "Identity/revision mismatch")
        for (record_id,), row in identity.items():
            latest = max((r for (rid, _), r in records[kind].items() if rid == record_id), key=lambda r: r["revision"])
            require(row["module_id"] == latest["module_id"], "Identity module mismatch")
            if kind == "session":
                require(row["workflow_status"] == latest["workflow_status"], "Current session/latest mismatch")
    require(sum(r["workflow_status"] == "running" for r in rows["sessions"]) <= 1, "Multiple current running sessions")
    expected_intervals, expected_memberships, expected_links = [], [], []
    for row in rows["session_revisions"]:
        for position, item in enumerate(row["record"]["intervals"]):
            expected_intervals.append({"session_id": row["session_id"], "revision": row["revision"], "position": position,
                                       "start_at": item["start"]["at"], "end_at": item["end"]["at"] if item["end"] else None, "record": item})
    for row in rows["milestone_revisions"]:
        expected_memberships.extend({"milestone_id": row["milestone_id"], "revision": row["revision"], "module_id": row["module_id"], "task_id": tid}
                                    for tid in row["record"]["task_ids"])
    for row in rows["outcome_revisions"]:
        expected_links.append({key: row["record"][key] for key in COLUMNS["outcome_links"]})
    for table, expected in (("session_intervals", expected_intervals), ("milestone_task_links", expected_memberships), ("outcome_links", expected_links)):
        require(sorted(map(canonical, rows[table])) == sorted(map(canonical, expected)), "Interval/link JSON mismatch")
    validate_receipts(rows, modules, configs, records)


def validate_receipts(rows, modules, configs, records):
    command_records = {row["record"]["command_id"]: row["record"] for group in records.values() for row in group.values()}
    for receipt in rows["receipts"]:
        require(bool(re.fullmatch(r"[0-9a-f]{64}", receipt["fingerprint"])), "Invalid receipt fingerprint")
        response = receipt["response"]
        require(set(response) == {"schema_version", "command_id", "status", "recorded_at", "result"}, "Invalid receipt response")
        require(type(response["schema_version"]) is int and response["schema_version"] == 1 and response["status"] == "ok", "Invalid receipt version/status")
        require(response["command_id"] == receipt["command_id"] and response["recorded_at"] == receipt["recorded_at"], "Receipt metadata mismatch")
        result = response["result"]
        require(type(result) is dict, "Invalid receipt result")
        if receipt["command_id"] in command_records:
            require(canonical(command_records[receipt["command_id"]]) == canonical(result), "Receipt changed immutable command result")
        if "id" in result:
            parse_model(ROW_MODELS["modules"], result)
            uuid(result["id"])
            if result["parent_id"] is not None:
                uuid(result["parent_id"])
                require(result["parent_id"] != result["id"], "Invalid historical self-parent")
            parse_model(c.Named, {"name": result["name"]})
            require(result["state"] in ("active", "disabled", "archived"), "Invalid historical module state")
            module = modules.get(result["id"])
            require(module is not None and module["created_at"] == result["created_at"], "Missing receipt module")
            require(result["parent_id"] is None or result["parent_id"] in modules, "Missing receipt parent")
        elif "config" in result:
            parse_model(ROW_MODELS["module_config_revisions"], result)
            config = configs.get((result["module_id"], result["revision"]))
            require(config is not None and canonical(config) == canonical(result) and result["created_at"] == receipt["recorded_at"], "Incompatible configuration receipt")
        else:
            matched = False
            for kind, id_key in IDS.items():
                if id_key in result and "revision" in result and kind + "_revisions" in SPECS:
                    # Metric/outcome links also contain other entity IDs; require full result equality.
                    row = records[kind].get((result[id_key], result["revision"]))
                    if row is not None and canonical(row["record"]) == canonical(result):
                        require(result["command_id"] == receipt["command_id"] and result["recorded_at"] == receipt["recorded_at"], "Incompatible revision receipt")
                        matched = True
                        break
            require(matched, "Missing or incompatible receipt revision")
