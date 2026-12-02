"""M2 acceptance with temporary databases and explicitly synthetic definitions."""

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
from life_os.domain import require_active


def envelope(operation, **payload):
    return {"schema_version": 1, "command_id": str(uuid4()), "command_type": "module." + operation,
            "issued_at": "2026-01-01T00:00:00Z",
            "provenance": {"channel": "manual", "client_id": "synthetic-test", "actor": "test"},
            "payload": payload}


def submit(db, data):
    return service.submit(db, parse(json.dumps(data, ensure_ascii=False)))


def mutate(db, operation, **payload):
    return submit(db, envelope(operation, **payload))["result"]


def create(db, name="synthetic", parent_id=None):
    return mutate(db, "create", name=name, parent_id=parent_id)["id"]


def config():
    return {"schema_version": 1,
            "event_types": [{"id": str(uuid4()), "name": "synthetic event", "fields": [
                {"name": "amount", "value_type": "number", "required": True},
                {"name": "note", "value_type": "text", "required": False}]}],
            "metrics": [{"id": str(uuid4()), "name": "synthetic metric", "value_type": "number",
                         "unit": "items", "min_value": 0, "max_value": 10, "aggregation": "sum"}],
            "task_defaults": {"title_hint": "synthetic hint", "planned_duration_minutes": 20}}


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "synthetic.sqlite3"
    storage.initialize(path)
    return path


def snapshot(db):
    with sqlite3.connect(db) as conn:
        return tuple(conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
                     for table in ("modules", "module_config_revisions", "receipts"))


def test_move_rename_and_cycle_atomicity(db):
    root, other = create(db), create(db)
    child = create(db, parent_id=root)
    grandchild = create(db, parent_id=child)
    revision = mutate(db, "configure", module_id=child, config=config())
    before = snapshot(db)
    for target in (root, child, grandchild):
        with pytest.raises(ContractError, match="subtree"):
            mutate(db, "move", module_id=root, parent_id=target)
        assert snapshot(db) == before
    with pytest.raises(ContractError, match="exist"):
        mutate(db, "move", module_id=child, parent_id=str(uuid4()))
    moved = mutate(db, "move", module_id=child, parent_id=other)
    original = next(row for row in before[0] if row[0] == child)
    assert moved["id"] == child and moved["created_at"] == original[4]
    assert moved["parent_id"] == other
    renamed = mutate(db, "rename", module_id=child, name="改名后的合成模块")
    assert renamed["id"] == child and renamed["name"] == "改名后的合成模块"
    assert service.config_history(db, child)["result"] == [revision]
    modules = {row["id"]: row for row in service.list_modules(db)["result"]}
    assert modules[grandchild]["parent_id"] == child
    assert mutate(db, "move", module_id=child, parent_id=None)["parent_id"] is None


def test_ancestor_precedence_and_restore_preserves_own_states(db):
    root = create(db)
    child = create(db, parent_id=root)
    leaf = create(db, parent_id=child)
    archived_child = create(db, parent_id=root)
    mutate(db, "disable", module_id=child)
    mutate(db, "archive", module_id=archived_child)
    mutate(db, "archive", module_id=root)
    modules = {m["id"]: m for m in service.list_modules(db, include_inactive=True)["result"]}
    assert all(m["effective_state"] == "archived" for m in modules.values())
    assert modules[leaf]["state"] == "active" and modules[child]["state"] == "disabled"
    assert service.list_modules(db)["result"] == []
    for blocked in (root, child, leaf, archived_child):
        with pytest.raises(ContractError, match="inactive"):
            require_active(modules, blocked)
        with pytest.raises(ContractError, match="inactive"):
            create(db, parent_id=blocked)
    mutate(db, "restore", module_id=root)
    modules = {m["id"]: m for m in service.list_modules(db, include_inactive=True)["result"]}
    assert modules[child]["state"] == "disabled" and modules[leaf]["effective_state"] == "disabled"
    assert modules[archived_child]["state"] == "archived"
    with pytest.raises(ContractError):
        mutate(db, "move", module_id=root, parent_id=archived_child)
    other = create(db)
    with pytest.raises(ContractError, match="inactive"):
        mutate(db, "move", module_id=other, parent_id=leaf)
    mutate(db, "enable", module_id=child)
    assert {m["id"] for m in service.list_modules(db)["result"]} == {root, child, leaf, other}
    mutate(db, "disable", module_id=root)
    mutate(db, "enable", module_id=leaf)  # Own-state management allowed beneath blocked ancestor.
    modules = {m["id"]: m for m in service.list_modules(db, include_inactive=True)["result"]}
    assert modules[leaf]["effective_state"] == "disabled"
    mutate(db, "move", module_id=leaf, parent_id=other)
    assert leaf in {m["id"] for m in service.list_modules(db)["result"]}


@pytest.mark.parametrize("operation", ["rename", "move", "disable", "enable", "archive", "restore", "configure"])
def test_repeat_every_added_command_before_current_rules(db, operation):
    target, parent = create(db), create(db)
    if operation == "enable":
        mutate(db, "disable", module_id=target)
    if operation == "restore":
        mutate(db, "archive", module_id=target)
    payload = {"module_id": target}
    if operation == "rename":
        payload["name"] = "new"
    if operation == "move":
        payload["parent_id"] = parent
    if operation == "configure":
        payload["config"] = config()
    request = envelope(operation, **payload)
    first = submit(db, request)
    # Change current state after the successful command, then reopen via init.
    mutate(db, "archive", module_id=parent)
    mutate(db, "archive", module_id=target)
    storage.initialize(db)
    before = snapshot(db)
    assert submit(db, request) == first
    assert snapshot(db) == before
    changed = copy.deepcopy(request)
    changed["provenance"]["actor"] = "another"
    with pytest.raises(ContractError, match="different input"):
        submit(db, changed)
    assert snapshot(db) == before


def test_lifecycle_transitions_and_noop(db):
    target = create(db)
    for operation in ("enable", "restore", "disable", "disable", "enable", "archive", "archive"):
        mutate(db, operation, module_id=target)
    before = snapshot(db)
    for operation in ("enable", "disable"):
        with pytest.raises(ContractError, match="Restore"):
            mutate(db, operation, module_id=target)
        assert snapshot(db) == before
    mutate(db, "restore", module_id=target)
    mutate(db, "disable", module_id=target)
    with pytest.raises(ContractError, match="enable"):
        mutate(db, "restore", module_id=target)


def test_history_full_replacement_and_no_inheritance(db):
    root = create(db)
    child = create(db, parent_id=root)
    original = config()
    first = mutate(db, "configure", module_id=root, config=original)
    changed = copy.deepcopy(original)
    changed["metrics"][0]["aggregation"] = "mean"
    second = mutate(db, "configure", module_id=root, config=changed)
    assert [first["revision"], second["revision"]] == [1, 2]
    assert first["config"]["metrics"][0]["id"] == second["config"]["metrics"][0]["id"]
    third = mutate(db, "configure", module_id=root, config={})
    assert third["revision"] == 3 and third["config"]["metrics"] == []
    assert service.config_history(db, child)["result"] == []
    mutate(db, "archive", module_id=root)
    assert service.config_history(db, root)["result"] == [first, second, third]
    assert first["config"]["metrics"][0]["aggregation"] == "sum"
    # Config is editable even while archived; no domain records/tasks are generated.
    mutate(db, "configure", module_id=root, config=changed)
    with sqlite3.connect(db) as conn:
        assert {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")} == {
            "modules", "receipts", "module_config_revisions", "activity_revisions", "metric_revisions",
            "tasks", "task_revisions", "milestone_revisions", "milestone_task_links",
            "sessions", "session_revisions", "session_intervals", "outcome_revisions", "outcome_links"}


INVALID_CONFIGS = [
    {"unknown": True}, {"schema_version": 2}, {"schema_version": True},
    {"event_types": [{"id": str(uuid4()), "name": "e", "fields": [{"name": "f", "value_type": "object", "required": True}]}]},
    {"task_defaults": {"unknown": 1}}, {"task_defaults": {"planned_duration_minutes": 0}},
    {"task_defaults": {"planned_duration_minutes": True}}, {"task_defaults": {"planned_duration_minutes": "10"}},
    {"task_defaults": {"title_hint": "  "}},
    {"event_types": [{"id": str(uuid4()), "name": "e", "unknown": 1}]},
    {"event_types": [{"id": str(uuid4()), "name": "e", "fields": [{"name": "f", "value_type": "text", "required": "yes"}]}]},
    {"event_types": [{"id": str(uuid4()), "name": "e", "fields": [{"name": "f", "value_type": "text", "required": True, "script": "literal"}]}]},
]


@pytest.mark.parametrize("patch", [
    {"value_type": "decimal"}, {"aggregation": "median"}, {"aggregation": "SUM"},
    {"unit": " "}, {"unit": 10}, {"value_type": "text"}, {"value_type": "boolean"},
    {"min_value": 11}, {"min_value": True}, {"max_value": "10"},
    {"value_type": "integer", "min_value": 0.5}, {"expression": "SELECT * FROM modules"},
    {"value_type": "boolean", "unit": None, "min_value": None, "max_value": None, "aggregation": "sum"},
    {"value_type": "text", "unit": None, "min_value": None, "max_value": None, "aggregation": "mean"},
])
def test_invalid_metric_config_leaves_no_receipt(db, patch):
    cfg = config()
    cfg["metrics"][0].update(patch)
    target = create(db)
    before = snapshot(db)
    with pytest.raises((ValidationError, ValueError)):
        mutate(db, "configure", module_id=target, config=cfg)
    assert snapshot(db) == before


@pytest.mark.parametrize("cfg", INVALID_CONFIGS)
def test_invalid_config_defaults_and_nested_fields(db, cfg):
    target = create(db)
    before = snapshot(db)
    with pytest.raises((ValidationError, ValueError)):
        mutate(db, "configure", module_id=target, config=cfg)
    assert snapshot(db) == before


def test_duplicate_definitions_fields_and_nonfinite(db):
    target = create(db)
    before = snapshot(db)
    for duplicate in ("metrics", "event_types", "fields"):
        cfg = config()
        items = cfg["event_types"][0]["fields"] if duplicate == "fields" else cfg[duplicate]
        items.append(copy.deepcopy(items[0]))
        with pytest.raises(ValidationError):
            mutate(db, "configure", module_id=target, config=cfg)
    cfg = config()
    cfg["metrics"][0]["id"] = cfg["event_types"][0]["id"]
    with pytest.raises(ValidationError):
        mutate(db, "configure", module_id=target, config=cfg)
    raw = json.dumps(envelope("configure", module_id=target, config=config()))
    for bad in (raw.replace('"min_value": 0', '"min_value": 1e999'),
                raw.replace('"min_value": 0', '"min_value": 0, "min_value": 0')):
        with pytest.raises(ValueError):
            parse(bad)
    assert snapshot(db) == before


@pytest.mark.parametrize("value_type,unit,aggregation", [
    ("number", "seconds", "mean"), ("integer", None, "sum"),
    ("boolean", None, "count"), ("text", None, "last"),
])
def test_valid_primitive_definitions(db, value_type, unit, aggregation):
    cfg = config()
    cfg["metrics"][0].update(value_type=value_type, unit=unit, aggregation=aggregation,
                             min_value=None, max_value=None)
    cfg["event_types"][0]["fields"][0]["value_type"] = value_type
    result = mutate(db, "configure", module_id=create(db), config=cfg)
    assert result["config"]["metrics"][0]["value_type"] == value_type


@pytest.mark.parametrize("operation", ["rename", "move", "disable", "configure"])
def test_receipt_failure_rolls_back_added_business_writes(db, operation):
    target, parent = create(db), create(db)
    payload = {"module_id": target}
    if operation == "rename":
        payload["name"] = "new"
    if operation == "move":
        payload["parent_id"] = parent
    if operation == "configure":
        payload["config"] = config()
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
    before = snapshot(db)
    with pytest.raises(sqlite3.IntegrityError):
        mutate(db, operation, **payload)
    assert snapshot(db) == before


def m1_fixture(path):
    """Frozen M1 schema/fingerprint, deliberately independent of current initialization."""
    request = envelope("create", name="M1 合成父节点", parent_id=None)
    root, child = str(uuid4()), str(uuid4())
    rows = [(root, None, request["payload"]["name"], "active", "2026-01-01T00:00:00Z"),
            (child, root, "M1 synthetic child", "active", "2026-01-02T00:00:00Z")]
    response = {"schema_version": 1, "command_id": request["command_id"], "status": "ok",
                "recorded_at": rows[0][4], "result": dict(zip(("id", "parent_id", "name", "state", "created_at"), rows[0]))}
    normalized = copy.deepcopy(request)
    normalized["provenance"]["source_ref"] = None  # M1 model_dump includes this default.
    canonical = json.dumps({k: v for k, v in normalized.items() if k != "command_id"},
                           sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    receipt = (request["command_id"], hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
               json.dumps(response, ensure_ascii=False), rows[0][4])
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE modules (id TEXT PRIMARY KEY, parent_id TEXT REFERENCES modules(id), name TEXT NOT NULL CHECK(length(trim(name)) > 0 AND length(name) <= 120), state TEXT NOT NULL CHECK(state = 'active'), created_at TEXT NOT NULL)")
        conn.execute("CREATE INDEX modules_parent ON modules(parent_id)")
        conn.execute("CREATE TABLE receipts (command_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, response TEXT NOT NULL, recorded_at TEXT NOT NULL)")
        conn.executemany("INSERT INTO modules VALUES (?, ?, ?, ?, ?)", rows)
        conn.execute("INSERT INTO receipts VALUES (?, ?, ?, ?)", receipt)
        conn.execute("PRAGMA user_version = 1")
    return request, response, rows, receipt


def test_populated_m1_migration_preserves_rows_and_original_receipt(tmp_path):
    path = tmp_path / "m1.sqlite3"
    request, response, rows, receipt = m1_fixture(path)
    with pytest.raises(ContractError, match="db init"):
        service.list_modules(path)
    storage.initialize(path)
    storage.initialize(path)
    with storage.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert sorted(map(tuple, conn.execute("SELECT * FROM modules"))) == sorted(rows)
        assert tuple(conn.execute("SELECT * FROM receipts").fetchone()) == receipt
    mutate(path, "disable", module_id=rows[0][0])
    assert submit(path, request) == response  # Original M1 bytes/fingerprint survive current state.
    mutate(path, "configure", module_id=rows[1][0], config=config())
    assert len(service.list_modules(path, include_inactive=True)["result"]) == 2


def test_migration_failure_is_atomic(tmp_path, monkeypatch):
    path = tmp_path / "m1.sqlite3"
    _, _, rows, receipt = m1_fixture(path)
    connect = storage.connect

    def fail_create(*args, **kwargs):
        conn = connect(*args, **kwargs)
        conn.set_authorizer(lambda action, name, *_: sqlite3.SQLITE_DENY
                            if action == sqlite3.SQLITE_CREATE_TABLE and name == "module_config_revisions"
                            else sqlite3.SQLITE_OK)
        return conn

    monkeypatch.setattr(storage, "connect", fail_create)
    with pytest.raises(sqlite3.DatabaseError):
        storage.initialize(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert sorted(conn.execute("SELECT * FROM modules").fetchall()) == sorted(rows)
        assert conn.execute("SELECT * FROM receipts").fetchone() == receipt
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='modules_v2'").fetchone() is None
    monkeypatch.setattr(storage, "connect", connect)
    storage.initialize(path)


def test_cli_m2_uses_shared_boundary(tmp_path):
    env = dict(os.environ, LIFE_OS_DATA_DIR=str(tmp_path / "store"), PYTHONIOENCODING="utf-8")

    def run(*args, input_text=None):
        result = subprocess.run([sys.executable, "-m", "life_os", "--json", *args],
                                input=input_text, env=env, text=True, encoding="utf-8", capture_output=True)
        return result.returncode, json.loads(result.stdout)

    assert run("db", "init")[0] == 0
    target = run("module", "create", "合成模块")[1]["result"]["id"]
    for args in (("rename", target, "合成新名"), ("move", target, "--root"),
                 ("disable", target), ("enable", target), ("archive", target), ("restore", target)):
        assert run("module", *args)[0] == 0
    assert run("module", "configure", target, "-", input_text=json.dumps(config()))[0] == 0
    assert len(run("module", "config-history", target)[1]["result"]) == 1
    assert run("module", "configure", target, "-", input_text='{"metrics": [], "metrics": []}')[0] == 2
    assert run("module", "move", target)[0] == 2
    assert run("module", "config-history", "invalid-id")[0] == 2
    assert run("module", "config-history", str(uuid4()))[0] == 3
    assert run("module", "disable", target)[0] == 0
    assert run("module", "list")[1]["result"] == []
    assert run("module", "list", "--include-inactive")[1]["result"][0]["effective_state"] == "disabled"
