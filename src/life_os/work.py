"""Session/outcome application operations, called only inside service.submit's transaction."""

import json
from uuid import uuid4

from .contracts import ContractError
from .domain import (closed_intervals, require_active, session_duration, session_transition,
                     time_point, validate_evidence)


def previous_record(conn, kind, payload):
    record_id = str(getattr(payload, kind + "_id"))
    row = conn.execute(f"SELECT record FROM {kind}_revisions WHERE {kind}_id = ? ORDER BY revision DESC LIMIT 1",
                       (record_id,)).fetchone()
    if row is None:
        raise ContractError("NOT_FOUND", "Record does not exist")
    previous = json.loads(row["record"])
    if payload.expected_revision != previous["revision"]:
        raise ContractError("CONFLICT", "Operation must target the latest revision")
    return previous


def revision_result(command, timestamp, kind, record_id, module_id, content, previous):
    revision = previous["revision"] + 1 if previous else 1
    changed = previous is not None and any(previous[key] != value for key, value in content.items())
    payload = command.payload
    validate_evidence(payload, command.provenance, revision, changed=changed, correction=previous is not None)
    return {"schema_version": 1, kind + "_id": record_id, "module_id": module_id,
            "revision": revision, "previous_revision": previous["revision"] if previous else None,
            **content, "evidence_status": payload.evidence_status,
            "confirmation": payload.confirmation.model_dump(mode="json") if payload.confirmation else None,
            "verification": payload.verification.model_dump(mode="json") if payload.verification else None,
            "command_id": str(command.command_id), "provenance": command.provenance.model_dump(mode="json"),
            "created_at": previous["created_at"] if previous else timestamp, "recorded_at": timestamp,
            ("update_reason" if kind == "session" else "correction_reason"): payload.reason if previous else None}


def check_task(conn, task_id, module_id):
    if task_id is None:
        return
    row = conn.execute("SELECT module_id FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
    if row is None:
        raise ContractError("NOT_FOUND", "Linked task does not exist")
    if row["module_id"] != module_id:
        raise ContractError("CONFLICT", "Linked task must belong to the same module")


def apply_session(conn, command, timestamp, modules):
    operation = command.command_type.split(".")[1]
    payload = command.payload
    previous = previous_record(conn, "session", payload) if operation not in ("start", "record") else None
    record_id = previous["session_id"] if previous else str(uuid4())
    module_id = previous["module_id"] if previous else str(payload.module_id)
    # The closing exception is intentionally narrow: no metadata/link/time correction.
    if operation not in ("pause", "end", "cancel"):
        require_active(modules, module_id)
    if operation in ("start", "record", "update"):
        content = {"title": payload.title, "task_id": str(payload.task_id) if payload.task_id else None,
                   "planned_duration_minutes": payload.planned_duration_minutes}
        check_task(conn, content["task_id"], module_id)
    else:
        content = {key: previous[key] for key in ("title", "task_id", "planned_duration_minutes")}

    if operation == "update":
        content.update({key: previous[key] for key in ("workflow_status", "intervals", "last_action")})
    else:
        point = time_point(payload.action_at, payload.source_timezone)
        if operation == "start":
            state, intervals = "running", [{"start": point, "end": None}]
        elif operation in ("record", "correct"):
            if previous is not None and previous["workflow_status"] not in ("ended", "cancelled"):
                raise ContractError("CONFLICT", "Time correction requires an ended or cancelled session")
            state = previous["workflow_status"] if previous else payload.workflow_status
            intervals = closed_intervals(payload.intervals, point)
        else:
            state, intervals = session_transition(previous, operation, point)
        content.update(workflow_status=state, intervals=intervals, last_action=point)
    content["closed_duration_microseconds"] = session_duration(content["intervals"])
    content["has_open_interval"] = content["workflow_status"] == "running"
    if content["workflow_status"] == "running":
        running = conn.execute("SELECT session_id FROM sessions WHERE workflow_status = 'running' AND session_id <> ?",
                               (record_id,)).fetchone()
        if running is not None:
            raise ContractError("CONFLICT", f"Running session {running['session_id']}; explicitly pause/end/cancel it first")
    result = revision_result(command, timestamp, "session", record_id, module_id, content, previous)
    if previous is None:
        conn.execute("INSERT INTO sessions (session_id, module_id, workflow_status) VALUES (?, ?, ?)",
                     (record_id, module_id, content["workflow_status"]))
    else:
        conn.execute("UPDATE sessions SET workflow_status = ? WHERE session_id = ?", (content["workflow_status"], record_id))
    conn.execute("""INSERT INTO session_revisions
                    (session_id, revision, previous_revision, module_id, task_id, workflow_status, record, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                 (record_id, result["revision"], result["previous_revision"], module_id, result["task_id"],
                  result["workflow_status"], json.dumps(result, ensure_ascii=False), timestamp))
    for position, interval in enumerate(result["intervals"]):
        conn.execute("INSERT INTO session_intervals (session_id, revision, position, start_at, end_at, record) VALUES (?, ?, ?, ?, ?, ?)",
                     (record_id, result["revision"], position, interval["start"]["at"],
                      interval["end"]["at"] if interval["end"] else None, json.dumps(interval, ensure_ascii=False)))
    return result


def apply_outcome(conn, command, timestamp, modules):
    payload = command.payload
    previous = previous_record(conn, "outcome", payload) if command.command_type == "outcome.correct" else None
    record_id = previous["outcome_id"] if previous else str(uuid4())
    module_id = previous["module_id"] if previous else str(payload.module_id)
    require_active(modules, module_id)
    content = {"statement": payload.statement, "completion_status": payload.completion_status}
    for kind in ("task", "session", "milestone"):
        linked_id = getattr(payload, kind + "_id")
        linked_revision = getattr(payload, kind + "_revision")
        content[kind + "_id"] = str(linked_id) if linked_id else None
        content[kind + "_revision"] = linked_revision
        if linked_id is not None:
            row = conn.execute(f"SELECT module_id FROM {kind}_revisions WHERE {kind}_id = ? AND revision = ?",
                               (str(linked_id), linked_revision)).fetchone()
            if row is None:
                raise ContractError("NOT_FOUND", "Linked revision does not exist")
            if row["module_id"] != module_id:
                raise ContractError("CONFLICT", "Linked revision must belong to the same module")
    result = revision_result(command, timestamp, "outcome", record_id, module_id, content, previous)
    conn.execute("""INSERT INTO outcome_revisions
                    (outcome_id, revision, previous_revision, module_id, completion_status, record, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                 (record_id, result["revision"], result["previous_revision"], module_id, result["completion_status"],
                  json.dumps(result, ensure_ascii=False), timestamp))
    conn.execute("""INSERT INTO outcome_links
                    (outcome_id, revision, module_id, task_id, task_revision, session_id, session_revision, milestone_id, milestone_revision)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                 (record_id, result["revision"], module_id, content["task_id"], content["task_revision"],
                  content["session_id"], content["session_revision"], content["milestone_id"], content["milestone_revision"]))
    return result
