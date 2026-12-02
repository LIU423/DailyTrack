import hashlib
import json
from datetime import datetime, timezone
from uuid import uuid4

from .contracts import ContractError
from .domain import (effective_state, get_module, next_state, require_active, validate_move,
                     validate_activity, validate_metric, validate_evidence, resolve_task_defaults)
from .storage import check_version, connect
from .work import apply_outcome, apply_session


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def command_fingerprint(command):
    data = command.model_dump(mode="json", exclude={"command_id"})
    if command.command_type == "task.create":
        # Omission selects a default; an explicit null duration suppresses it.
        for key in ("title", "planned_duration_minutes"):
            if key not in command.payload.model_fields_set:
                data["payload"].pop(key)
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def replay_receipt(conn, command):
    receipt = conn.execute("SELECT fingerprint, response FROM receipts WHERE command_id = ?",
                           (str(command.command_id),)).fetchone()
    if receipt is None:
        return None
    if receipt["fingerprint"] != command_fingerprint(command):
        raise ContractError("CONFLICT", "Command ID was used for different input")
    return json.loads(receipt["response"])


def apply_with_receipt(conn, command, timestamp):
    """Apply a new command and record its response in the caller's transaction."""
    result = apply_command(conn, command, timestamp)
    response = {"schema_version": 1, "command_id": str(command.command_id), "status": "ok",
                "recorded_at": timestamp, "result": result}
    conn.execute("INSERT INTO receipts VALUES (?, ?, ?, ?)",
                 (str(command.command_id), command_fingerprint(command),
                  json.dumps(response, ensure_ascii=False), timestamp))
    return response


def submit(path, command, *, admit=None):
    """Apply the command atomically, with optional transport admission for the matched request."""
    conn = connect(path)
    try:
        check_version(conn)
        conn.execute("BEGIN IMMEDIATE")
        response = replay_receipt(conn, command)
        if admit is not None:
            admit(conn, replay=response is not None)
        if response is not None:
            conn.commit()
            return response
        response = apply_with_receipt(conn, command, now())
        conn.commit()
        return response
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def read_modules(conn):
    rows = conn.execute("SELECT id, parent_id, name, state, created_at FROM modules ORDER BY created_at, id").fetchall()
    return {row["id"]: dict(row) for row in rows}


def apply_command(conn, command, timestamp):
    modules = read_modules(conn)
    if command.command_type.startswith("session."):
        return apply_session(conn, command, timestamp, modules)
    if command.command_type.startswith("outcome."):
        return apply_outcome(conn, command, timestamp, modules)
    if command.command_type.startswith(("activity.", "metric.")):
        return apply_record(conn, command, timestamp, modules)
    if command.command_type.startswith(("task.", "milestone.")):
        return apply_intention(conn, command, timestamp, modules)
    payload = command.payload
    operation = command.command_type.removeprefix("module.")
    if operation == "create":
        parent = str(payload.parent_id) if payload.parent_id else None
        if parent is not None:
            if parent not in modules:
                raise ContractError("NOT_FOUND", "Parent module does not exist")
            require_active(modules, parent)
        module = {"id": str(uuid4()), "parent_id": parent, "name": payload.name, "state": "active", "created_at": timestamp}
        conn.execute("INSERT INTO modules (id, parent_id, name, state, created_at) VALUES (:id, :parent_id, :name, :state, :created_at)", module)
        return module

    module_id = str(payload.module_id)
    module = get_module(modules, module_id)
    if operation == "rename":
        module["name"] = payload.name
        conn.execute("UPDATE modules SET name = ? WHERE id = ?", (payload.name, module_id))
    elif operation == "move":
        parent = str(payload.parent_id) if payload.parent_id else None
        validate_move(modules, module_id, parent)
        module["parent_id"] = parent
        conn.execute("UPDATE modules SET parent_id = ? WHERE id = ?", (parent, module_id))
    elif operation == "configure":
        revision = conn.execute("SELECT COALESCE(MAX(revision), 0) + 1 FROM module_config_revisions WHERE module_id = ?", (module_id,)).fetchone()[0]
        config = payload.config.model_dump(mode="json")
        conn.execute("INSERT INTO module_config_revisions VALUES (?, ?, ?, ?)", (module_id, revision, json.dumps(config, ensure_ascii=False, allow_nan=False), timestamp))
        return {"module_id": module_id, "revision": revision, "config": config, "created_at": timestamp}
    else:
        module["state"] = next_state(module["state"], operation)
        conn.execute("UPDATE modules SET state = ? WHERE id = ?", (module["state"], module_id))
    return module


def record_spec(kind):
    # Only internal literal names enter SQL identifiers; user input is always bound.
    if kind == "activity":
        return "activity_revisions", "event_id", "event_type_id", "event_types"
    if kind == "metric":
        return "metric_revisions", "observation_id", "metric_id", "metrics"
    raise ValueError("Unknown record kind")


def fact_content(payload, kind):
    occurred = payload.occurred_at
    content = {"occurred_at": occurred.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if occurred else None,
               "occurred_offset": occurred.isoformat()[len(occurred.replace(tzinfo=None).isoformat()):] if occurred else None,
               "source_timezone": payload.source_timezone}
    if kind == "activity":
        content.update(fields=payload.fields, completion_status=payload.completion_status)
    else:
        content.update(value=payload.value, unit=payload.unit,
                       event_id=str(payload.event_id) if payload.event_id else None,
                       event_revision=payload.event_revision)
    return content


def read_record_definition(conn, module_id, definition_id, definition_revision, definitions_key):
    row = conn.execute("SELECT config FROM module_config_revisions WHERE module_id = ? AND revision = ?",
                       (module_id, definition_revision)).fetchone()
    if row is None:
        raise ContractError("NOT_FOUND", "Configuration revision does not exist in this module")
    for definition in json.loads(row["config"])[definitions_key]:
        if definition["id"] == definition_id:
            return definition
    raise ContractError("NOT_FOUND", "Definition does not exist in the selected module revision")


def apply_record(conn, command, timestamp, modules):
    kind, operation = command.command_type.split(".")
    table, id_key, definition_key, definitions_key = record_spec(kind)
    payload = command.payload
    previous = None
    if operation == "correct":
        record_id = str(getattr(payload, id_key))
        row = conn.execute(f"SELECT record FROM {table} WHERE {id_key} = ? ORDER BY revision DESC LIMIT 1", (record_id,)).fetchone()
        if row is None:
            raise ContractError("NOT_FOUND", "Record does not exist")
        previous = json.loads(row["record"])
        if payload.expected_revision != previous["revision"]:
            raise ContractError("CONFLICT", "Correction must target the latest revision")
        module_id, definition_id, definition_revision = (previous["module_id"], previous[definition_key], previous["definition_revision"])
        revision = previous["revision"] + 1
    else:
        record_id, revision = str(uuid4()), 1
        module_id, definition_id, definition_revision = str(payload.module_id), str(getattr(payload, definition_key)), payload.definition_revision
    require_active(modules, module_id)
    definition = read_record_definition(conn, module_id, definition_id, definition_revision, definitions_key)
    content = fact_content(payload, kind)
    changed = previous is not None and any(previous[key] != value for key, value in content.items())
    validate_evidence(payload, command.provenance, revision, changed=changed, correction=previous is not None)
    if kind == "activity":
        validate_activity(payload.fields, definition)
    else:
        validate_metric(payload.value, payload.unit, definition)
        if payload.event_id is not None:
            event = conn.execute("SELECT module_id FROM activity_revisions WHERE event_id = ? AND revision = ?",
                                 (str(payload.event_id), payload.event_revision)).fetchone()
            if event is None:
                raise ContractError("NOT_FOUND", "Linked activity revision does not exist")
            if event["module_id"] != module_id:
                raise ContractError("CONFLICT", "Linked activity must belong to the same module")
    result = {"schema_version": 1, id_key: record_id, "revision": revision,
              "previous_revision": previous["revision"] if previous else None,
              "module_id": module_id, definition_key: definition_id, "definition_revision": definition_revision,
              **content, "evidence_status": payload.evidence_status,
              "confirmation": payload.confirmation.model_dump(mode="json") if payload.confirmation else None,
              "verification": payload.verification.model_dump(mode="json") if payload.verification else None,
              "provenance": command.provenance.model_dump(mode="json"), "command_id": str(command.command_id),
              "recorded_at": timestamp, "correction_reason": payload.reason if previous else None}
    columns = [id_key, "revision", "previous_revision", "module_id", "definition_revision"]
    if kind == "metric":
        columns += ["event_id", "event_revision"]
    columns += ["record", "recorded_at"]
    values = [result[key] for key in columns[:-2]] + [json.dumps(result, ensure_ascii=False, allow_nan=False), timestamp]
    conn.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})", values)
    return result


def list_records(path, kind, *, module_id=None, definition_id=None, record_id=None, history=False):
    table, id_key, definition_key, _ = record_spec(kind)
    conn = connect(path, readonly=True)
    try:
        check_version(conn)
        conn.execute("BEGIN")
        if module_id is not None and not conn.execute("SELECT 1 FROM modules WHERE id = ?", (module_id,)).fetchone():
            raise ContractError("NOT_FOUND", "Module does not exist")
        if record_id is not None and not conn.execute(f"SELECT 1 FROM {table} WHERE {id_key} = ?", (record_id,)).fetchone():
            raise ContractError("NOT_FOUND", "Record does not exist")
        conditions, values = [], []
        if module_id is not None:
            conditions.append("r.module_id = ?")
            values.append(module_id)
        if record_id is not None:
            conditions.append(f"r.{id_key} = ?")
            values.append(record_id)
        if not history:
            conditions.append(f"r.revision = (SELECT MAX(h.revision) FROM {table} h WHERE h.{id_key} = r.{id_key})")
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        rows = conn.execute(f"SELECT r.record FROM {table} r{where} ORDER BY r.recorded_at, r.{id_key}, r.revision", values)
        records = [json.loads(row["record"]) for row in rows]
        if definition_id is not None:
            records = [record for record in records if record[definition_key] == definition_id]
        return {"schema_version": 1, "status": "ok", "result": records}
    finally:
        conn.close()


def work_record_spec(kind):
    if kind == "task":
        return "task_revisions", "task_id"
    if kind == "milestone":
        return "milestone_revisions", "milestone_id"
    if kind == "session":
        return "session_revisions", "session_id"
    if kind == "outcome":
        return "outcome_revisions", "outcome_id"
    raise ValueError("Unknown work record kind")


def apply_intention(conn, command, timestamp, modules):
    kind, operation = command.command_type.split(".")
    table, id_key = work_record_spec(kind)
    payload, previous = command.payload, None
    if operation == "update":
        record_id = str(getattr(payload, id_key))
        row = conn.execute(f"SELECT record FROM {table} WHERE {id_key} = ? ORDER BY revision DESC LIMIT 1", (record_id,)).fetchone()
        if row is None:
            raise ContractError("NOT_FOUND", "Record does not exist")
        previous = json.loads(row["record"])
        if payload.expected_revision != previous["revision"]:
            raise ContractError("CONFLICT", "Update must target the latest revision")
        module_id, revision = previous["module_id"], previous["revision"] + 1
    else:
        record_id, module_id, revision = str(uuid4()), str(payload.module_id), 1
    require_active(modules, module_id)
    content = {"title": payload.title,
               "due_at": payload.model_dump(mode="json")["due_at"],
               "workflow_status": payload.workflow_status, "completion_status": payload.completion_status}
    if kind == "task":
        defaults_revision = previous["defaults_revision"] if previous else payload.defaults_revision
        title, duration = payload.title, payload.planned_duration_minutes
        if previous is None:
            config = None
            if defaults_revision is not None:
                row = conn.execute("SELECT config FROM module_config_revisions WHERE module_id = ? AND revision = ?",
                                   (module_id, defaults_revision)).fetchone()
                if row is None:
                    raise ContractError("NOT_FOUND", "Configuration revision does not exist in this module")
                config = json.loads(row["config"])
            title, duration = resolve_task_defaults(payload, config)
        content.update(title=title, planned_duration_minutes=duration)
    else:
        content["task_ids"] = [str(task_id) for task_id in payload.task_ids]
        for task_id in content["task_ids"]:
            task = conn.execute("SELECT module_id FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            if task is None:
                raise ContractError("NOT_FOUND", "Linked task does not exist")
            if task["module_id"] != module_id:
                raise ContractError("CONFLICT", "Linked task must belong to the same module")
    changed = previous is not None and any(previous[key] != value for key, value in content.items())
    validate_evidence(payload, command.provenance, revision, changed=changed, correction=previous is not None)
    result = {"schema_version": 1, id_key: record_id, "module_id": module_id,
              "revision": revision, "previous_revision": previous["revision"] if previous else None,
              **content, "evidence_status": payload.evidence_status,
              "confirmation": payload.confirmation.model_dump(mode="json") if payload.confirmation else None,
              "verification": payload.verification.model_dump(mode="json") if payload.verification else None,
              "provenance": command.provenance.model_dump(mode="json"), "command_id": str(command.command_id),
              "created_at": previous["created_at"] if previous else timestamp, "recorded_at": timestamp,
              "update_reason": payload.reason if previous else None}
    if kind == "task":
        result["defaults_revision"] = defaults_revision
        if previous is None:
            conn.execute("INSERT INTO tasks (task_id, module_id) VALUES (?, ?)", (record_id, module_id))
    columns = [id_key, "revision", "previous_revision", "module_id", "workflow_status", "completion_status"]
    if kind == "task":
        columns.append("defaults_revision")
    values = [result[key] for key in columns] + [json.dumps(result, ensure_ascii=False, allow_nan=False), timestamp]
    conn.execute(f"INSERT INTO {table} ({', '.join(columns)}, record, recorded_at) VALUES ({', '.join('?' for _ in values)})", values)
    if kind == "milestone":
        for task_id in result["task_ids"]:
            conn.execute("INSERT INTO milestone_task_links (milestone_id, revision, module_id, task_id) VALUES (?, ?, ?, ?)",
                         (record_id, revision, module_id, task_id))
    return result


def list_intentions(path, kind, *, module_id=None, record_id=None, history=False):
    return list_work_records(path, kind, module_id=module_id, record_id=record_id, history=history)


def list_work_records(path, kind, *, module_id=None, record_id=None, history=False):
    table, id_key = work_record_spec(kind)
    conn = connect(path, readonly=True)
    try:
        check_version(conn)
        conn.execute("BEGIN")
        if module_id is not None and not conn.execute("SELECT 1 FROM modules WHERE id = ?", (module_id,)).fetchone():
            raise ContractError("NOT_FOUND", "Module does not exist")
        if record_id is not None and not conn.execute(f"SELECT 1 FROM {table} WHERE {id_key} = ?", (record_id,)).fetchone():
            raise ContractError("NOT_FOUND", "Record does not exist")
        conditions, values = [], []
        for key, value in (("module_id", module_id), (id_key, record_id)):
            if value is not None:
                conditions.append(f"r.{key} = ?")
                values.append(value)
        if not history:
            conditions.append(f"r.revision = (SELECT MAX(h.revision) FROM {table} h WHERE h.{id_key} = r.{id_key})")
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        rows = conn.execute(f"SELECT r.record FROM {table} r{where} ORDER BY r.recorded_at, r.{id_key}, r.revision", values)
        return {"schema_version": 1, "status": "ok", "result": [json.loads(row["record"]) for row in rows]}
    finally:
        conn.close()


def list_modules(path, *, include_inactive=False):
    conn = connect(path, readonly=True)
    try:
        check_version(conn)
        conn.execute("BEGIN")
        modules = read_modules(conn)
        revisions = dict(conn.execute("SELECT module_id, MAX(revision) FROM module_config_revisions GROUP BY module_id").fetchall())
        result = []
        for module in modules.values():
            state = effective_state(modules, module["id"])
            if include_inactive or state == "active":
                result.append({**module, "effective_state": state, "config_revision": revisions.get(module["id"], 0)})
        return {"schema_version": 1, "status": "ok", "result": result}
    finally:
        conn.close()


def config_history(path, module_id):
    conn = connect(path, readonly=True)
    try:
        check_version(conn)
        conn.execute("BEGIN")
        if not conn.execute("SELECT 1 FROM modules WHERE id = ?", (module_id,)).fetchone():
            raise ContractError("NOT_FOUND", "Module does not exist")
        rows = conn.execute("SELECT module_id, revision, config, created_at FROM module_config_revisions WHERE module_id = ? ORDER BY revision", (module_id,)).fetchall()
        return {"schema_version": 1, "status": "ok", "result": [{**dict(row), "config": json.loads(row["config"])} for row in rows]}
    finally:
        conn.close()
