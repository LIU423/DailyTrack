"""Module and typed record rules; no CLI or database dependencies."""

import math
from copy import deepcopy
from datetime import datetime, timezone

from .contracts import ContractError


def get_module(modules, module_id):
    if module_id not in modules:
        raise ContractError("NOT_FOUND", "Module does not exist")
    return modules[module_id]


def effective_state(modules, module_id):
    state = "active"
    while module_id is not None:
        module = get_module(modules, module_id)
        if module["state"] == "archived":
            return "archived"
        if module["state"] == "disabled":
            state = "disabled"
        module_id = module["parent_id"]
    return state


def require_active(modules, module_id):
    """Admission rule for a new child and, from M3, new domain records."""
    if effective_state(modules, module_id) != "active":
        raise ContractError("CONFLICT", "Module or an ancestor is inactive")


def validate_move(modules, module_id, parent_id):
    get_module(modules, module_id)
    ancestor = parent_id
    while ancestor is not None:
        if ancestor == module_id:
            raise ContractError("CONFLICT", "Cannot move a module into its own subtree")
        ancestor = get_module(modules, ancestor)["parent_id"]
    if parent_id is not None:
        require_active(modules, parent_id)


def next_state(current, operation):
    if operation in ("enable", "disable") and current == "archived":
        raise ContractError("CONFLICT", "Restore the archived module first")
    if operation == "restore" and current == "disabled":
        raise ContractError("CONFLICT", "Use enable for a disabled module")
    return {"enable": "active", "disable": "disabled", "archive": "archived", "restore": "active"}[operation]


def validate_value(value, value_type):
    valid = {"number": type(value) in (int, float), "integer": type(value) is int,
             "boolean": type(value) is bool, "text": type(value) is str}[value_type]
    if not valid or (type(value) is float and not math.isfinite(value)):
        raise ContractError("VALIDATION_ERROR", "Value does not match the definition type")


def validate_activity(fields, definition):
    declared = {field["name"]: field for field in definition["fields"]}
    if fields.keys() - declared.keys():
        raise ContractError("VALIDATION_ERROR", "Activity contains undeclared fields")
    for name, field in declared.items():
        if name not in fields:
            if field["required"]:
                raise ContractError("VALIDATION_ERROR", "Activity is missing a required field")
        else:
            validate_value(fields[name], field["value_type"])


def validate_metric(value, unit, definition):
    validate_value(value, definition["value_type"])
    if unit != definition["unit"]:
        raise ContractError("VALIDATION_ERROR", "Unit must match the pinned definition exactly")
    if ((definition["min_value"] is not None and value < definition["min_value"])
            or (definition["max_value"] is not None and value > definition["max_value"])):
        raise ContractError("VALIDATION_ERROR", "Metric value is outside the defined range")


def validate_evidence(payload, provenance, revision, *, changed=False, correction=False):
    if (not provenance.actor.strip() or not provenance.client_id.strip()
            or (provenance.source_ref is not None and not provenance.source_ref.strip())):
        raise ContractError("VALIDATION_ERROR", "Record provenance must not contain blank metadata")
    if (correction or payload.evidence_status == "unverified") and not (provenance.source_ref or "").strip():
        raise ContractError("VALIDATION_ERROR", "A nonblank provenance source_ref is required")
    if payload.verification is not None:
        if changed:
            raise ContractError("VALIDATION_ERROR", "Changed facts require new verification after correction")
        if payload.verification.content_revision != revision:
            raise ContractError("VALIDATION_ERROR", "Verification must refer to the resulting record revision")


def resolve_task_defaults(payload, config):
    defaults = config["task_defaults"] if config is not None else None
    if config is not None and defaults is None:
        raise ContractError("VALIDATION_ERROR", "Selected configuration has no task defaults")
    title, duration = payload.title, payload.planned_duration_minutes
    if defaults is not None:
        if "title" not in payload.model_fields_set:
            title = defaults["title_hint"]
        if "planned_duration_minutes" not in payload.model_fields_set:
            duration = defaults["planned_duration_minutes"]
    if title is None:
        raise ContractError("VALIDATION_ERROR", "Supply a title or select defaults containing a title")
    return title, duration


def time_point(value, source_timezone=None):
    return {"at": value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "offset": value.isoformat()[len(value.replace(tzinfo=None).isoformat()):],
            "source_timezone": source_timezone}


def instant(point):
    return datetime.fromisoformat(point["at"])


def closed_intervals(items, terminal):
    intervals, previous_end = [], None
    for item in items:
        start = time_point(item.start_at, item.start_timezone)
        end = time_point(item.end_at, item.end_timezone)
        if instant(end) < instant(start) or (previous_end is not None and instant(start) < previous_end):
            raise ContractError("VALIDATION_ERROR", "Intervals must be ordered, nonnegative and nonoverlapping")
        intervals.append({"start": start, "end": end})
        previous_end = instant(end)
    if previous_end is not None and instant(terminal) < previous_end:
        raise ContractError("VALIDATION_ERROR", "Terminal action cannot precede the last interval end")
    return intervals


def session_transition(previous, operation, point):
    state = previous["workflow_status"]
    transitions = {("running", "pause"): "paused", ("paused", "resume"): "running",
                   ("running", "end"): "ended", ("paused", "end"): "ended",
                   ("running", "cancel"): "cancelled", ("paused", "cancel"): "cancelled"}
    if (state, operation) not in transitions:
        raise ContractError("CONFLICT", "Session state does not allow this action")
    if instant(point) < instant(previous["last_action"]):
        raise ContractError("VALIDATION_ERROR", "Action cannot precede the previous action")
    intervals = deepcopy(previous["intervals"])
    if operation == "resume":
        intervals.append({"start": point, "end": None})
    elif state == "running":
        intervals[-1]["end"] = point
    return transitions[state, operation], intervals


def session_duration(intervals):
    duration = 0
    for interval in intervals:
        if interval["end"] is not None:
            delta = instant(interval["end"]) - instant(interval["start"])
            duration += (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds
    return duration
