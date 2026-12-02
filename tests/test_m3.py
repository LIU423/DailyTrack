"""M3 acceptance: temporary stores and synthetic facts only."""

import copy
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from uuid import uuid4

import pytest
from pydantic import ValidationError

from life_os import service, storage
from life_os.contracts import ContractError, parse


def envelope(command_type, payload, source=None):
    return {"schema_version": 1, "command_id": str(uuid4()), "command_type": command_type,
            "issued_at": "2026-01-01T00:00:00Z",
            "provenance": {"channel": "manual", "client_id": "synthetic-test", "actor": "synthetic user", "source_ref": source},
            "payload": payload}


def submit(db, request):
    return service.submit(db, parse(json.dumps(request, ensure_ascii=False, allow_nan=False)))


def mutate(db, operation, **payload):
    return submit(db, envelope("module." + operation, payload))["result"]


def definitions():
    return {"schema_version": 1, "event_types": [{"id": str(uuid4()), "name": "synthetic activity", "fields": [
        {"name": name, "value_type": name, "required": True} for name in ("number", "integer", "boolean", "text")
    ] + [{"name": "optional", "value_type": "text", "required": False}]}], "metrics": [
        {"id": str(uuid4()), "name": kind, "value_type": kind, "unit": "items" if kind in ("number", "integer") else None,
         "min_value": 0 if kind in ("number", "integer") else None,
         "max_value": 10 if kind in ("number", "integer") else None,
         "aggregation": "last"} for kind in ("number", "integer", "boolean", "text")], "task_defaults": None}


@pytest.fixture
def world(tmp_path):
    db = tmp_path / "synthetic.sqlite3"
    storage.initialize(db)
    parent = mutate(db, "create", name="synthetic parent", parent_id=None)["id"]
    module = mutate(db, "create", name="synthetic child", parent_id=parent)["id"]
    config = definitions()
    mutate(db, "configure", module_id=module, config=config)
    return db, parent, module, config


def activity(world, **changes):
    _, _, module, config = world
    payload = {"module_id": module, "event_type_id": config["event_types"][0]["id"], "definition_revision": 1,
               "occurred_at": None, "evidence_status": "unknown",
               "fields": {"number": 2.5, "integer": 2, "boolean": False, "text": "合成记录"}}
    payload.update(changes)
    return envelope("activity.record", payload)


def metric(world, index=0, **changes):
    _, _, module, config = world
    payload = {"module_id": module, "metric_id": config["metrics"][index]["id"], "definition_revision": 1,
               "occurred_at": None, "evidence_status": "unknown", "value": (2.5, 2, False, "synthetic")[index],
               "unit": config["metrics"][index]["unit"]}
    payload.update(changes)
    return envelope("metric.record", payload)


def correct(record, kind, **changes):
    common = ("occurred_at", "source_timezone", "evidence_status", "confirmation", "verification")
    fields = ("fields", "completion_status") if kind == "activity" else ("value", "unit", "event_id", "event_revision")
    payload = {key: copy.deepcopy(record[key]) for key in (*common, *fields)}
    # Preserve the original occurrence offset in the full replacement payload.
    if record["occurred_at"] is not None:
        from datetime import datetime, timezone, timedelta
        offset = record["occurred_offset"]
        sign = 1 if offset[0] == "+" else -1
        hours, minutes = map(int, offset[1:].split(":")[:2])
        payload["occurred_at"] = datetime.fromisoformat(record["occurred_at"]).astimezone(
            timezone(sign * timedelta(hours=hours, minutes=minutes))).isoformat()
    id_key = "event_id" if kind == "activity" else "observation_id"
    payload.update({id_key: record[id_key], "expected_revision": record["revision"], "reason": "synthetic correction"})
    payload.update(changes)
    return envelope(kind + ".correct", payload, "synthetic:user-correction")


def records(db, kind, **filters):
    return service.list_records(db, kind, **filters)["result"]


def snapshot(db):
    with sqlite3.connect(db) as conn:
        return tuple(conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall() for table in (
            "modules", "module_config_revisions", "activity_revisions", "metric_revisions", "receipts"))


def reject_unchanged(db, request, code=None):
    before = snapshot(db)
    with pytest.raises((ContractError, ValidationError, ValueError)) as exc:
        submit(db, request)
    if code:
        assert isinstance(exc.value, ContractError) and exc.value.code == code
    assert snapshot(db) == before


def verification(revision):
    return {"actor": "synthetic verifier", "verified_at": "2026-01-02T08:00:00+08:00",
            "reference": "synthetic:verification", "content_revision": revision}


def confirmation():
    return {"actor": "synthetic user", "confirmed_at": "2026-01-01T08:00:00+08:00", "statement": "Explicit synthetic confirmation"}


def test_four_types_unknown_time_and_offsets(world):
    db, _, module, _ = world
    event = submit(db, activity(world))["result"]
    assert event["occurred_at"] is None and event["occurred_offset"] is None
    assert event["recorded_at"] and event["completion_status"] is None
    for index in range(4):
        saved = submit(db, metric(world, index))["result"]
        assert type(saved["value"]) is type((2.5, 2, False, "synthetic")[index])
        assert saved["definition_revision"] == 1 and saved["module_id"] == module
        assert saved["occurred_at"] is None and "completion_status" not in saved
    saved = submit(db, activity(world, occurred_at="2026-01-02T01:30:00+08:00", source_timezone="Asia/Shanghai"))["result"]
    assert saved["occurred_at"] == "2026-01-01T17:30:00Z"
    assert saved["occurred_offset"] == "+08:00" and saved["source_timezone"] == "Asia/Shanghai"
    assert len(records(db, "activity")) == 2 and len(records(db, "metric")) == 4


@pytest.mark.parametrize("field,value", [("number", True), ("number", "2"), ("integer", 2.0),
    ("integer", False), ("boolean", 0), ("boolean", "true"), ("text", 2), ("text", None), ("optional", None)])
def test_event_type_rejection(world, field, value):
    request = activity(world)
    request["payload"]["fields"][field] = value
    reject_unchanged(world[0], request)


def test_event_required_unknown_and_empty_text(world):
    request = activity(world)
    del request["payload"]["fields"]["text"]
    reject_unchanged(world[0], request, "VALIDATION_ERROR")
    request = activity(world)
    request["payload"]["fields"]["undeclared"] = 1
    reject_unchanged(world[0], request, "VALIDATION_ERROR")
    request = activity(world)
    request["payload"]["fields"]["text"] = ""
    assert submit(world[0], request)["result"]["fields"]["text"] == ""


@pytest.mark.parametrize("index,changes", [(0, {"value": True}), (0, {"value": "2"}), (0, {"value": -0.1}),
    (0, {"value": 10.1}), (0, {"unit": "other"}), (0, {"unit": None}), (1, {"value": 1.0}),
    (1, {"value": False}), (2, {"value": 1}), (2, {"unit": "items"}), (3, {"value": 1}),
    (0, {"value": None}), (0, {"definition_revision": True}), (0, {"definition_revision": 1.0}),
    (0, {"definition_revision": 0}), (0, {"occurred_at": "2026-01-01T00:00:00"}), (0, {"extra": 1}),
    (0, {"event_id": str(uuid4())}), (0, {"event_revision": 1}), (0, {"source_timezone": " "})])
def test_metric_strict_boundary(world, index, changes):
    reject_unchanged(world[0], metric(world, index, **changes))


def test_nonfinite_and_required_null_unit(world):
    db = world[0]
    raw = json.dumps(metric(world)).replace('"value": 2.5', '"value": 1e999')
    before = snapshot(db)
    with pytest.raises(ValueError):
        parse(raw)
    assert snapshot(db) == before
    request = metric(world, 2)
    del request["payload"]["unit"]
    reject_unchanged(db, request)
    request = activity(world)
    del request["payload"]["occurred_at"]
    reject_unchanged(db, request)
    for value in (0, 10):
        assert submit(db, metric(world, value=value))["result"]["value"] == value


def test_definition_identity_revision_and_old_interpretation(world):
    db, parent, module, config = world
    original = submit(db, metric(world))["result"]
    for request in (activity(world, definition_revision=2), metric(world, definition_revision=2),
                    activity(world, module_id=parent), metric(world, module_id=parent),
                    activity(world, event_type_id=config["metrics"][0]["id"]),
                    metric(world, metric_id=config["event_types"][0]["id"])):
        reject_unchanged(db, request, "NOT_FOUND")
    newer = copy.deepcopy(config)
    newer["metrics"][0].update(value_type="text", unit=None, min_value=None, max_value=None)
    newer["event_types"] = []
    mutate(db, "configure", module_id=module, config=newer)
    submit(db, activity(world))  # Explicitly retained revision remains valid.
    reject_unchanged(db, metric(world, definition_revision=2), "VALIDATION_ERROR")
    new_record = submit(db, metric(world, definition_revision=2, value="new typed fact", unit=None))["result"]
    assert new_record["definition_revision"] == 2
    updated = submit(db, correct(original, "metric", value=3.5))["result"]
    assert updated["definition_revision"] == 1 and updated["unit"] == "items"
    reject_unchanged(db, correct(updated, "metric", value="text", unit=None), "VALIDATION_ERROR")
    assert records(db, "metric", record_id=original["observation_id"], history=True)[0] == original


@pytest.mark.parametrize("state", ["disable", "archive"])
@pytest.mark.parametrize("ancestor", [False, True])
def test_inactive_blocks_all_new_revisions_but_retains_history(world, state, ancestor):
    db, parent, module, _ = world
    event = submit(db, activity(world))["result"]
    observation = submit(db, metric(world))["result"]
    mutate(db, state, module_id=parent if ancestor else module)
    for request in (activity(world), metric(world), correct(event, "activity"), correct(observation, "metric")):
        reject_unchanged(db, request, "CONFLICT")
    assert records(db, "activity", module_id=module) == [event]
    assert records(db, "metric", module_id=module, history=True) == [observation]


@pytest.mark.parametrize("changes", [
    {"evidence_status": "confirmed"}, {"evidence_status": "verified"},
    {"evidence_status": "unverified"}, {"confirmation": confirmation()}, {"verification": verification(1)},
    {"evidence_status": "confirmed", "confirmation": {"actor": "u", "confirmed_at": "2026-01-01T00:00:00Z"}},
    {"evidence_status": "confirmed", "confirmation": {**confirmation(), "actor": " "}},
    {"evidence_status": "confirmed", "confirmation": {**confirmation(), "confirmed_at": "2026-01-01T00:00:00"}},
    {"evidence_status": "confirmed", "confirmation": {**confirmation(), "extra": 1}},
    {"evidence_status": "verified", "verification": {**verification(1), "reference": " "}},
    {"evidence_status": "verified", "verification": {**verification(1), "actor": " "}},
    {"evidence_status": "verified", "verification": {**verification(1), "verified_at": "2026-01-01T00:00:00"}},
    {"evidence_status": "verified", "verification": {**verification(1), "content_revision": True}},
    {"evidence_status": "verified", "verification": {**verification(1), "content_revision": 2}},
])
def test_evidence_rejections_are_atomic(world, changes):
    reject_unchanged(world[0], activity(world, **changes))


def test_evidence_and_confirmed_incomplete_are_independent(world):
    db = world[0]
    request = activity(world, completion_status="incomplete", evidence_status="confirmed", confirmation=confirmation())
    request["provenance"]["channel"] = "agent"  # Can relay supplied assertion, not infer one.
    saved = submit(db, request)["result"]
    assert saved["completion_status"] == "incomplete" and saved["evidence_status"] == "confirmed"
    assert saved["confirmation"]["confirmed_at"] == "2026-01-01T00:00:00Z"
    ref_only = confirmation()
    del ref_only["statement"]
    ref_only["reference"] = "synthetic:user-statement"
    assert submit(db, activity(world, evidence_status="confirmed", confirmation=ref_only))["result"]["confirmation"]["reference"]
    request = metric(world, evidence_status="unverified")
    request["provenance"]["source_ref"] = "synthetic:claim"
    assert submit(db, request)["result"]["evidence_status"] == "unverified"
    saved = submit(db, metric(world, evidence_status="verified", verification=verification(1)))["result"]
    assert saved["verification"]["content_revision"] == 1


@pytest.mark.parametrize("key", ["actor", "client_id", "source_ref"])
def test_m3_provenance_rejects_blank_without_changing_old_models(world, key):
    request = activity(world)
    request["provenance"][key] = " "
    reject_unchanged(world[0], request, "VALIDATION_ERROR")


@pytest.mark.parametrize("kind", ["activity", "metric"])
@pytest.mark.parametrize("correction", [False, True])
def test_every_new_command_retries_before_current_rules_and_conflicts(world, kind, correction):
    db = world[0]
    request = (activity if kind == "activity" else metric)(world)
    if correction:
        request = correct(submit(db, request)["result"], kind)
    response = submit(db, request)
    mutate(db, "archive", module_id=world[1])
    storage.initialize(db)
    assert submit(db, request) == response
    conflict = copy.deepcopy(request)
    conflict["provenance"]["source_ref"] = "synthetic:different-source"
    reject_unchanged(db, conflict, "CONFLICT")
    # Retrying does not append even when the original response is no longer latest.
    assert len(records(db, kind, history=True)) == (2 if correction else 1)


def test_query_order_and_receipt_free_reads(world, monkeypatch):
    db = world[0]
    monkeypatch.setattr(service, "now", lambda: "2026-02-01T00:00:00Z")
    saved = [submit(db, activity(world))["result"] for _ in range(3)]
    saved.append(submit(db, correct(saved[0], "activity"))["result"])
    before = snapshot(db)
    ordered = records(db, "activity", history=True)
    assert ordered == sorted(saved, key=lambda record: (record["recorded_at"], record["event_id"], record["revision"]))
    assert len(records(db, "activity", record_id=saved[0]["event_id"])) == 1
    assert records(db, "activity", definition_id=str(uuid4())) == []
    assert snapshot(db) == before


@pytest.mark.parametrize("kind", ["activity", "metric"])
def test_storage_rejects_null_predecessor_for_correction(world, kind):
    db = world[0]
    original = submit(db, (activity if kind == "activity" else metric)(world))["result"]
    revised = submit(db, correct(original, kind))["result"]
    table = "activity_revisions" if kind == "activity" else "metric_revisions"
    # SQLite CHECK accepts NULL unless the predecessor's presence is explicit.
    with storage.connect(db) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(f"UPDATE {table} SET previous_revision = NULL WHERE revision = ?", (revised["revision"],))
    assert len(records(db, kind, history=True)) == 2


@pytest.mark.parametrize("kind", ["activity", "metric"])
def test_correction_verification_history_retry_and_stale_target(world, kind):
    db = world[0]
    request = (activity if kind == "activity" else metric)(world, evidence_status="verified", verification=verification(1))
    original = submit(db, request)["result"]
    changes = {"fields": {**original["fields"], "integer": 4}} if kind == "activity" else {"value": 4}
    reject_unchanged(db, correct(original, kind, **changes, verification=verification(2)), "VALIDATION_ERROR")
    correction = correct(original, kind, **changes, evidence_status="unverified", verification=None)
    revised = submit(db, correction)["result"]
    assert revised["revision"] == 2 and revised["previous_revision"] == 1 and revised["verification"] is None
    reverified = submit(db, correct(revised, kind, evidence_status="verified", verification=verification(3)))["result"]
    assert reverified["revision"] == 3 and reverified["verification"]["content_revision"] == 3
    assert records(db, kind) == [reverified]
    assert records(db, kind, history=True) == [original, revised, reverified]
    reject_unchanged(db, correct(original, kind, evidence_status="unknown", verification=None), "CONFLICT")
    mutate(db, "archive", module_id=world[1])
    assert submit(db, correction)["result"] == revised
    assert submit(db, request)["result"] == original
    conflict = copy.deepcopy(correction)
    conflict["payload"]["reason"] = "changed input"
    reject_unchanged(db, conflict, "CONFLICT")


@pytest.mark.parametrize("changes", [
    {"occurred_at": "2026-01-01T00:00:00Z"}, {"source_timezone": "UTC"},
    {"completion_status": "incomplete"}, {"fields": {"number": 2.5, "integer": 2, "boolean": False, "text": "changed"}},
])
def test_all_activity_fact_changes_invalidate_verification(world, changes):
    original = submit(world[0], activity(world, evidence_status="verified", verification=verification(1)))["result"]
    reject_unchanged(world[0], correct(original, "activity", **changes, verification=verification(2)), "VALIDATION_ERROR")


def test_offset_change_invalidates_and_correction_source_is_explicit(world):
    db = world[0]
    original = submit(db, activity(world, occurred_at="2026-01-01T08:00:00+08:00", evidence_status="verified", verification=verification(1)))["result"]
    reject_unchanged(db, correct(original, "activity", occurred_at="2026-01-01T00:00:00Z", verification=verification(2)))
    for reason in ("", " "):
        reject_unchanged(db, correct(original, "activity", reason=reason, verification=verification(2)))
    for source in (None, " "):
        request = correct(original, "activity", verification=verification(2))
        request["provenance"]["source_ref"] = source
        reject_unchanged(db, request)
    request = correct(original, "activity", verification=verification(2))
    request["payload"]["definition_revision"] = 2
    reject_unchanged(db, request)
    request = correct(original, "activity", verification=verification(2))
    del request["payload"]["evidence_status"]
    reject_unchanged(db, request)


def test_event_links_pin_revision_and_reject_wrong_module(world):
    db, parent, _, config = world
    event = submit(db, activity(world))["result"]
    linked = submit(db, metric(world, event_id=event["event_id"], event_revision=1))["result"]
    revised = submit(db, correct(event, "activity", completion_status="incomplete"))["result"]
    assert revised["revision"] == 2
    assert records(db, "metric")[0] == linked and linked["event_revision"] == 1
    reject_unchanged(db, metric(world, event_id=event["event_id"], event_revision=3), "NOT_FOUND")
    reject_unchanged(db, metric(world, event_id=str(uuid4()), event_revision=1), "NOT_FOUND")
    mutate(db, "configure", module_id=parent, config=config)
    reject_unchanged(db, metric(world, module_id=parent, event_id=event["event_id"], event_revision=1), "CONFLICT")
    original = submit(db, metric(world, evidence_status="verified", verification=verification(1)))["result"]
    reject_unchanged(db, correct(original, "metric", event_id=event["event_id"], event_revision=2, verification=verification(2)), "VALIDATION_ERROR")


@pytest.mark.parametrize("kind", ["activity", "metric"])
@pytest.mark.parametrize("correction", [False, True])
@pytest.mark.parametrize("failure", ["business", "receipt"])
def test_all_writes_and_receipts_rollback(world, kind, correction, failure):
    db = world[0]
    request = (activity if kind == "activity" else metric)(world)
    if correction:
        request = correct(submit(db, request)["result"], kind)
    target = "receipts" if failure == "receipt" else ("activity_revisions" if kind == "activity" else "metric_revisions")
    before = snapshot(db)
    with sqlite3.connect(db) as conn:
        conn.execute(f"CREATE TRIGGER synthetic_failure BEFORE INSERT ON {target} BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        submit(db, request)
    assert snapshot(db) == before
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TRIGGER synthetic_failure")
    saved = submit(db, request)
    assert submit(db, request) == saved


def test_queries_filter_history_and_missing_resource(world):
    db, _, module, config = world
    original = submit(db, metric(world))["result"]
    newer = submit(db, correct(original, "metric", value=4))["result"]
    assert records(db, "metric", module_id=module, definition_id=config["metrics"][0]["id"]) == [newer]
    assert records(db, "metric", record_id=original["observation_id"], history=True) == [original, newer]
    assert records(db, "metric", definition_id=str(uuid4())) == []
    for filters in ({"module_id": str(uuid4())}, {"record_id": str(uuid4())}):
        with pytest.raises(ContractError, match="does not exist"):
            records(db, "metric", **filters)
    reject_unchanged(db, correct({**original, "observation_id": str(uuid4())}, "metric"), "NOT_FOUND")


def frozen_m2(path):
    """Frozen schema-2 SQL and independently constructed receipt fingerprints."""
    module, config = str(uuid4()), definitions()
    created = "2026-01-01T00:00:00Z"
    request = envelope("module.configure", {"module_id": module, "config": config})
    response = {"schema_version": 1, "command_id": request["command_id"], "status": "ok", "recorded_at": created,
                "result": {"module_id": module, "revision": 1, "config": config, "created_at": created}}
    canonical = json.dumps({key: value for key, value in request.items() if key != "command_id"},
                           sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    receipt = (request["command_id"], hashlib.sha256(canonical.encode()).hexdigest(), json.dumps(response, ensure_ascii=False), created)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE modules (id TEXT PRIMARY KEY, parent_id TEXT REFERENCES modules(id), name TEXT NOT NULL CHECK(length(trim(name)) > 0 AND length(name) <= 120), state TEXT NOT NULL CHECK(state IN ('active', 'disabled', 'archived')), created_at TEXT NOT NULL)")
        conn.execute("CREATE INDEX modules_parent ON modules(parent_id)")
        conn.execute("CREATE TABLE receipts (command_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, response TEXT NOT NULL, recorded_at TEXT NOT NULL)")
        conn.execute("CREATE TABLE module_config_revisions (module_id TEXT NOT NULL REFERENCES modules(id), revision INTEGER NOT NULL CHECK(revision > 0), config TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(module_id, revision))")
        conn.execute("INSERT INTO modules VALUES (?, NULL, 'synthetic M2 module', 'active', ?)", (module, created))
        conn.execute("INSERT INTO module_config_revisions VALUES (?, 1, ?, ?)", (module, json.dumps(config), created))
        conn.execute("INSERT INTO receipts VALUES (?, ?, ?, ?)", receipt)
        conn.execute("PRAGMA user_version = 2")
    return request, response, module, config


def test_populated_m2_upgrade_original_receipt_and_foreign_keys(tmp_path):
    db = tmp_path / "m2.synthetic.sqlite3"
    request, response, module, config = frozen_m2(db)
    with sqlite3.connect(db) as conn:
        baseline = [conn.execute(f"SELECT * FROM {table}").fetchall() for table in ("modules", "module_config_revisions", "receipts")]
    for operation in (lambda: service.list_records(db, "activity"), lambda: submit(db, request)):
        with pytest.raises(ContractError, match="db init"):
            operation()
    storage.initialize(db)
    storage.initialize(db)
    with storage.connect(db) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        for table, rows in zip(("modules", "module_config_revisions", "receipts"), baseline):
            assert list(map(tuple, conn.execute(f"SELECT * FROM {table}"))) == rows
    mutate(db, "configure", module_id=module, config={})
    assert submit(db, request) == response
    world = db, None, module, config
    submit(db, activity(world))
    submit(db, metric(world))
    storage.initialize(db)
    assert submit(db, request) == response and len(records(db, "activity")) == 1


@pytest.mark.parametrize("from_version", [1, 2])
def test_schema3_migration_failure_rolls_back_all_versions(tmp_path, monkeypatch, from_version):
    db = tmp_path / "old.synthetic.sqlite3"
    if from_version == 2:
        frozen_m2(db)
    else:
        from test_m2 import m1_fixture
        m1_fixture(db)
    with sqlite3.connect(db) as conn:
        before = list(conn.iterdump())
    original = storage.connect

    def fail(*args, **kwargs):
        conn = original(*args, **kwargs)
        conn.set_authorizer(lambda action, name, *_: sqlite3.SQLITE_DENY
                            if action == sqlite3.SQLITE_CREATE_TABLE and name == "metric_revisions" else sqlite3.SQLITE_OK)
        return conn

    monkeypatch.setattr(storage, "connect", fail)
    with pytest.raises(sqlite3.DatabaseError):
        storage.initialize(db)
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == from_version
        assert list(conn.iterdump()) == before
    monkeypatch.setattr(storage, "connect", original)
    storage.initialize(db)


def test_cli_submit_queries_history_errors_and_retry(tmp_path):
    env = dict(os.environ, LIFE_OS_DATA_DIR=str(tmp_path / "store"), PYTHONIOENCODING="utf-8")

    def run(*args, input_text=None):
        result = subprocess.run([sys.executable, "-m", "life_os", "--json", *args], input=input_text,
                                env=env, text=True, encoding="utf-8", capture_output=True)
        return result.returncode, json.loads(result.stdout)

    assert run("activity", "list")[0] == 3 and not (tmp_path / "store").exists()
    assert run("db", "init")[0] == 0
    module = run("module", "create", "synthetic CLI")[1]["result"]["id"]
    config = definitions()
    assert run("module", "configure", module, "-", input_text=json.dumps(config))[0] == 0
    world = None, None, module, config
    for kind in ("activity", "metric"):
        request = (activity if kind == "activity" else metric)(world)
        code, response = run("submit", "-", input_text=json.dumps(request))
        assert code == 0
        assert run("submit", "-", input_text=json.dumps(request))[1] == response
        correction = correct(response["result"], kind)
        assert run("submit", "-", input_text=json.dumps(correction))[0] == 0
        assert len(run(kind, "list", "--module-id", module)[1]["result"]) == 1
        assert len(run(kind, "list", "--history")[1]["result"]) == 2
        assert run(kind, "list", "--module-id", "invalid")[0] == 2
        assert run(kind, "list", "--module-id", str(uuid4()))[0] == 3
        request["payload"]["evidence_status"] = "confirmed"
        assert run("submit", "-", input_text=json.dumps(request))[0] == 2
