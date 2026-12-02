"""M6 acceptance: temporary synthetic stores, fixed clock, no personal files."""

import copy
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from life_os import exchange, service, storage
from life_os.contracts import ContractError
from life_os.snapshots import SPECS, canonical
from test_m3 import activity, confirmation, correct, definitions, envelope, metric, mutate, submit, verification
from test_m4 import create, update
from test_m5 import (action, at, frozen_m4, input_intervals, links, metadata, outcome,
                     outcome_correction, retrospective, start, time_correction)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(service, "now", lambda: "2026-11-17T00:00:00Z")


def rows(db):
    conn = storage.connect(db, readonly=True)
    try:
        return exchange.read_rows(conn)
    finally:
        conn.close()


def semantic(db):
    return canonical(exchange.body(rows(db)))


def write_bundle(path, values, manifest=None):
    lines = exchange.body(values)
    info = {"format_version": 1, "store_schema_version": 5, "kind": "full", "created_at": "2026-11-17T00:00:00Z",
            "scope": {"module_id": None, "subtree": False}, "counts": {t: len(v) for t, v in values.items()}, "sha256": exchange.digest(lines)}
    info.update(manifest or {})
    path.write_text("\n".join(map(canonical, [{"manifest": info}, *lines])) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def populated(tmp_path):
    db = tmp_path / "source.synthetic.sqlite3"
    old_requests, _ = frozen_m4(db)
    storage.initialize(db)
    requests = list(old_requests)

    def save(request):
        response = submit(db, request)
        requests.append((copy.deepcopy(request), response))
        return response["result"]

    parent = save(envelope("module.create", {"name": "synthetic ancestor", "parent_id": None}))["id"]
    module = save(envelope("module.create", {"name": "合成模块", "parent_id": parent}))["id"]
    config = definitions()
    config["task_defaults"] = {"title_hint": "合成默认", "planned_duration_minutes": 25}
    save(envelope("module.configure", {"module_id": module, "config": config}))
    world = db, parent, module, config
    event = save(activity(world, occurred_at="2026-01-01T00:00:00+08:00", source_timezone="literal:Asia/Shanghai",
                          completion_status="incomplete", evidence_status="confirmed", confirmation=confirmation()))
    event = save(correct(event, "activity", fields={**event["fields"], "text": "literal: __import__('os'); SELECT * FROM modules"},
                         evidence_status="unknown", confirmation=None))
    for index in range(4):
        observation = save(metric(world, index, event_id=event["event_id"], event_revision=1))
        save(correct(observation, "metric", evidence_status="verified", verification=verification(2)))
    task = save(create(world, defaults_revision=1))
    task = save(update(task, workflow_status="in_progress", completion_status="incomplete"))
    milestone = save(create(world, "milestone", task_ids=[task["task_id"]]))
    save(update(milestone, "milestone", title="合成检查点修订"))
    ended = save(start(world, task_id=task["task_id"]))
    paused = save(action(ended, "pause", 10))
    resumed = save(action(paused, "resume", 20))
    ended = save(action(resumed, "end", 30))
    ended = save(metadata(ended, title="合成元数据"))
    ended = save(time_correction(ended, intervals=input_intervals(ended)))
    cancelled = save(start(world))
    save(action(cancelled, "cancel", 5))
    save(retrospective(world, action_at="2026-01-02T00:01:00+08:00", intervals=[
        {"start_at": "2026-01-01T23:59:59.999999+08:00", "end_at": "2026-01-01T16:00:00.000001+00:00",
         "start_timezone": "literal:start", "end_timezone": "literal:end"}]))
    paused = save(start(world))
    save(action(paused, "pause", 0))
    running = save(start(world))
    result = save(outcome(world, **links(task, running, milestone), completion_status="incomplete",
                          evidence_status="confirmed", confirmation=confirmation()))
    save(outcome_correction(result, statement="合成明确成果", evidence_status="unknown"))
    # Full configuration history and mutable-module historical receipt results.
    save(envelope("module.configure", {"module_id": module, "config": {"schema_version": 1}}))
    save(envelope("module.rename", {"module_id": module, "name": "合成重命名"}))
    save(envelope("module.archive", {"module_id": parent}))
    child = save(envelope("module.create", {"name": "synthetic unrelated", "parent_id": None}))["id"]
    return db, world, requests, child


def fresh(tmp_path, name="target"):
    db = tmp_path / (name + ".synthetic.sqlite3")
    storage.initialize(db)
    return db


def test_full_roundtrip_every_entity_history_receipt_retry_and_repeat(populated, tmp_path, monkeypatch):
    source, world, requests, _ = populated
    destination = fresh(tmp_path)
    bundle = tmp_path / "full.synthetic.jsonl"
    result = exchange.export_bundle(source, bundle)["result"]
    assert result["kind"] == "full" and all(result["counts"].values())
    before = semantic(destination)
    dry = exchange.import_bundle(destination, bundle, dry_run=True)["result"]
    assert dry["applicable"] and all(c["noop"] == 0 for c in dry["counts"].values())
    assert semantic(destination) == before
    applied = exchange.import_bundle(destination, bundle)["result"]
    assert applied["counts"] == dry["counts"]
    assert semantic(destination) == semantic(source)
    for _ in range(2):
        again = exchange.import_bundle(destination, bundle)["result"]
        assert all(c["insert"] == 0 for c in again["counts"].values())
        assert semantic(destination) == semantic(source)
    monkeypatch.setattr(service, "now", lambda: (_ for _ in ()).throw(AssertionError("No inferred clock or replay")))
    for request, response in requests:
        assert submit(destination, request) == response
    changed = copy.deepcopy(requests[-1][0])
    changed["provenance"]["actor"] = "changed synthetic actor"
    with pytest.raises(ContractError, match="different input"):
        submit(destination, changed)
    sessions = service.list_work_records(destination, "session")["result"]
    assert {r["workflow_status"] for r in sessions} == {"running", "paused", "ended", "cancelled"}
    assert next(r for r in sessions if r["workflow_status"] == "running")["intervals"][-1]["end"] is None
    assert any(r["closed_duration_microseconds"] == 2 for r in sessions)
    for kind in ("task", "milestone"):
        assert service.list_work_records(source, kind, history=True) == service.list_work_records(destination, kind, history=True)


@pytest.mark.parametrize("subtree", [False, True])
def test_scoped_export_closed_history_no_receipts_and_ancestor_metadata(populated, tmp_path, subtree):
    source, world, _, unrelated = populated
    # Select parent with subtree to exercise descendants; exact child otherwise.
    module_id = world[1] if subtree else world[2]
    bundle = tmp_path / "scope.synthetic.jsonl"
    exchange.export_bundle(source, bundle, module_id=module_id, subtree=subtree)
    manifest, values = exchange.load_bundle(bundle)
    assert manifest["kind"] == "scope" and values["receipts"] == []
    assert {r["id"] for r in values["modules"]} == {world[1], world[2]}
    assert unrelated not in canonical(values)
    assert all(r["module_id"] == world[2] for r in values["module_config_revisions"])
    destination = fresh(tmp_path)
    assert exchange.import_bundle(destination, bundle)["result"]["applicable"]
    assert rows(destination)["receipts"] == []
    # Receipt-free facts remain a valid subsequent full backup.
    exchange.export_bundle(destination, tmp_path / "after-scope.synthetic.jsonl")


def rejected(db, path, expected="VALIDATION_ERROR"):
    before = semantic(db)
    file_before = db.read_bytes()
    result = exchange.import_bundle(db, path, dry_run=True)["result"]
    assert not result["applicable"] and 1 <= len(result["issues"]) <= 20
    assert result["issues"][0]["code"] == expected
    assert semantic(db) == before and db.read_bytes() == file_before
    with pytest.raises(ContractError) as exc:
        exchange.import_bundle(db, path)
    assert exc.value.code == expected
    assert semantic(db) == before


@pytest.mark.parametrize("table", list(SPECS))
def test_same_key_changed_content_conflicts_whole_batch(populated, tmp_path, table):
    source = populated[0]
    values = rows(source)
    destination = fresh(tmp_path)
    # A valid candidate differing only at a fingerprint/module literal is enough
    # for those keys; other tables use valid snapshots from the same source but
    # change the target's raw row to exercise the PK comparison before union validation.
    exchange.import_bundle(destination, write_bundle(tmp_path / "original.jsonl", values))
    row = values[table][0]
    key = exchange.KEYS[table]
    col = "record" if "record" in row else "config" if "config" in row else "name" if table == "modules" else "fingerprint" if table == "receipts" else "module_id"
    with sqlite3.connect(destination) as conn:
        conn.execute(f"UPDATE {table} SET {col} = ? WHERE " + " AND ".join(k + " = ?" for k in key),
                     ("{}" if col in exchange.JSON_COLUMNS else "synthetic conflicting value", *(row[k] for k in key)))
    rejected(destination, tmp_path / "original.jsonl", "CONFLICT")


def corrupt(values, case):
    table, key, value = case
    row = values[table][0]
    if key.startswith("record."):
        row["record"][key.split(".", 1)[1]] = value
    else:
        row[key] = value


BAD_ROWS = [
    ("modules", "name", " "), ("modules", "id", "invalid"), ("modules", "state", "unknown"),
    ("module_config_revisions", "revision", True), ("module_config_revisions", "config", {"schema_version": 1}),
    ("activity_revisions", "record.fields", {"undeclared": 1}), ("activity_revisions", "record.occurred_offset", "+25:00"),
    ("activity_revisions", "record.definition_revision", 99), ("activity_revisions", "record.schema_version", True),
    ("metric_revisions", "record.value", True), ("metric_revisions", "record.unit", "wrong"),
    ("task_revisions", "record.workflow_status", "done"), ("task_revisions", "record.title", " "),
    ("task_revisions", "record.revision", True), ("task_revisions", "record.defaults_revision", 999),
    ("milestone_revisions", "record.task_ids", []), ("milestone_task_links", "module_id", str(uuid4())),
    ("sessions", "workflow_status", "cancelled"), ("session_revisions", "record.has_open_interval", False),
    ("session_revisions", "record.closed_duration_microseconds", -1),
    ("session_intervals", "start_at", "2020-01-01T00:00:00Z"), ("session_intervals", "position", True),
    ("outcome_revisions", "record.completion_status", "failed"), ("outcome_links", "task_revision", 999),
    ("receipts", "fingerprint", "bad"), ("receipts", "response", {}),
]


@pytest.mark.parametrize("case", BAD_ROWS)
def test_corrupt_rows_are_rejected_without_target_writes(populated, tmp_path, case):
    values = rows(populated[0])
    # Pick known M6 fixture rows where nullable/default facts would otherwise
    # make a corruption accidentally equal to the original frozen fixture.
    for table in values:
        if table.endswith("_revisions") and table != "module_config_revisions":
            values[table].sort(key=lambda r: r["record"]["recorded_at"], reverse=True)
    corrupt(values, case)
    rejected(fresh(tmp_path), write_bundle(tmp_path / "bad.jsonl", values))


@pytest.mark.parametrize("table", list(SPECS))
def test_unknown_row_field_and_duplicate_primary_key(populated, tmp_path, table):
    values = rows(populated[0])
    values[table][0]["unknown"] = "literal"
    target = fresh(tmp_path)
    rejected(target, write_bundle(tmp_path / "extra.jsonl", values))
    del values[table][0]["unknown"]
    values[table].append(copy.deepcopy(values[table][0]))
    rejected(target, write_bundle(tmp_path / "duplicate.jsonl", values))


@pytest.mark.parametrize("table", ["modules", "module_config_revisions", "activity_revisions", "tasks", "session_revisions", "session_intervals", "milestone_task_links", "outcome_links"])
def test_incomplete_bundle_cannot_borrow_target_dependencies(populated, tmp_path, table):
    values = rows(populated[0])
    destination = fresh(tmp_path)
    exchange.import_bundle(destination, write_bundle(tmp_path / "full.jsonl", values))
    values[table].clear()
    rejected(destination, write_bundle(tmp_path / "missing.jsonl", values))


@pytest.mark.parametrize("field,value,code", [
    ("format_version", 2, "UNSUPPORTED_VERSION"), ("format_version", True, "VALIDATION_ERROR"),
    ("store_schema_version", 4, "UNSUPPORTED_VERSION"), ("kind", "unknown", "VALIDATION_ERROR"),
    ("created_at", "2026-11-17T00:00:00", "VALIDATION_ERROR"), ("sha256", "0" * 64, "VALIDATION_ERROR"),
    ("scope", {"module_id": None, "subtree": True}, "VALIDATION_ERROR"), ("extra", 1, "VALIDATION_ERROR"),
])
def test_manifest_failures(populated, tmp_path, field, value, code):
    rejected(fresh(tmp_path), write_bundle(tmp_path / "manifest.jsonl", rows(populated[0]), {field: value}), code)


@pytest.mark.parametrize("raw", ["", "null\n", "{}\n", '{"manifest":{},"manifest":{}}\n', "NaN\n"])
def test_malformed_json_redacted_dry_run(tmp_path, raw):
    path = tmp_path / "invalid.jsonl"
    path.write_text(raw, encoding="utf-8")
    rejected(fresh(tmp_path), path)


def test_running_union_conflict_no_implicit_cleanup(populated, tmp_path):
    target = fresh(tmp_path)
    mid = mutate(target, "create", name="synthetic other store", parent_id=None)["id"]
    submit(target, start((target, None, mid, None)))
    path = write_bundle(tmp_path / "running.jsonl", rows(populated[0]))
    rejected(target, path, "CONFLICT")


@pytest.mark.parametrize("table,nth", [("modules", 2), ("session_revisions", 2), ("session_intervals", 2),
                                      ("milestone_task_links", 1), ("outcome_links", 1), ("receipts", 2)])
def test_import_write_failure_rolls_back_every_table(populated, tmp_path, monkeypatch, table, nth):
    target = fresh(tmp_path)
    before = semantic(target)
    path = write_bundle(tmp_path / "rollback.jsonl", rows(populated[0]))
    original = storage.connect

    class Fault:
        def __init__(self, conn):
            self.conn, self.hits = conn, 0

        def __getattr__(self, key):
            return getattr(self.conn, key)

        def execute(self, sql, params=()):
            if sql.startswith("INSERT INTO " + table + " "):
                self.hits += 1
                if self.hits == nth:
                    raise sqlite3.OperationalError("synthetic write fault")
            return self.conn.execute(sql, params)

    monkeypatch.setattr(storage, "connect", lambda path, **kw: Fault(original(path, **kw)))
    with pytest.raises(sqlite3.OperationalError):
        exchange.import_bundle(target, path)
    monkeypatch.setattr(storage, "connect", original)
    assert semantic(target) == before


@pytest.mark.parametrize("replace", [False, True])
@pytest.mark.parametrize("failure", ["serialize", "fsync", "publish"])
def test_export_file_failure_consistency(populated, tmp_path, monkeypatch, replace, failure):
    path = tmp_path / "destination.jsonl"
    if replace:
        path.write_bytes(b"previous synthetic backup")
    original = exchange.canonical
    if failure == "serialize":
        calls = 0

        def serialize(value):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise ValueError("synthetic serialization fault")
            return original(value)

        monkeypatch.setattr(exchange, "canonical", serialize)
    else:
        name = "fsync" if failure == "fsync" else "replace" if replace else "link"
        monkeypatch.setattr(exchange.os, name, lambda *a, **kw: (_ for _ in ()).throw(OSError("synthetic file fault")))
    with pytest.raises((ValueError, OSError)):
        exchange.publish(path, [{"synthetic": 1}, {"synthetic": 2}], replace=replace)
    assert path.read_bytes() == b"previous synthetic backup" if replace else not path.exists()
    assert list(tmp_path.glob(".life-os-exchange-*")) == []


def test_destination_protection_explicit_replace_and_input_order(populated, tmp_path):
    source = populated[0]
    path = tmp_path / "protected.jsonl"
    path.write_bytes(b"previous")
    with pytest.raises(ContractError) as exc:
        exchange.export_bundle(source, path)
    assert exc.value.code == "CONFLICT" and path.read_bytes() == b"previous"
    exchange.export_bundle(source, path, replace=True)
    for dest in (source, Path(str(source) + "-wal"), Path(str(source) + "-shm"), Path(str(source) + "-journal")):
        with pytest.raises(ContractError):
            exchange.export_bundle(source, dest, replace=True)
    content = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    content[1:] = reversed(content[1:])
    content[0]["manifest"]["sha256"] = exchange.digest(content[1:])
    path.write_text("\n".join(map(canonical, content)) + "\n", encoding="utf-8")
    target = fresh(tmp_path)
    exchange.import_bundle(target, path)
    assert semantic(target) == semantic(source)


def test_dry_run_missing_target_does_not_create_directory(populated, tmp_path):
    path = write_bundle(tmp_path / "bundle.jsonl", rows(populated[0]))
    target = tmp_path / "absent" / "store.sqlite3"
    result = exchange.import_bundle(target, path, dry_run=True)["result"]
    assert not result["applicable"] and result["issues"][0]["code"] == "NOT_FOUND"
    assert not target.parent.exists()


def test_cli_both_entry_points_roundtrip_dry_run_and_errors(tmp_path):
    clock_dir = tmp_path / "synthetic-clock"
    clock_dir.mkdir()
    (clock_dir / "sitecustomize.py").write_text("from life_os import service\nservice.now = lambda: '2026-11-17T00:00:00Z'\n", encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=str(clock_dir) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    bundle = tmp_path / "cli.synthetic.jsonl"

    def run(store, *args, installed=False, request=None):
        entry = [str(Path(sys.executable).parent / "Scripts" / "life-os.exe")] if installed else [sys.executable, "-m", "life_os"]
        response = subprocess.run([*entry, "--json", *args], input=json.dumps(request) if request else None,
                                  text=True, encoding="utf-8", capture_output=True, env={**env, "LIFE_OS_DATA_DIR": str(store)})
        assert "Traceback" not in response.stderr
        return response.returncode, json.loads(response.stdout)

    source, target = tmp_path / "source", tmp_path / "target"
    assert run(source, "db", "init")[0] == 0
    module = run(source, "module", "create", "合成 CLI", installed=True)[1]["result"]["id"]
    request = start((None, None, module, None))
    original = run(source, "submit", "-", request=request)[1]
    assert run(source, "exchange", "export", str(bundle))[0] == 0
    assert run(source, "exchange", "export", str(bundle))[0] == 3
    assert run(source, "exchange", "export", str(bundle), "--replace", installed=True)[0] == 0
    assert run(target, "exchange", "import", str(bundle), "--dry-run")[0] == 3
    assert not target.exists()
    assert run(target, "db", "init")[0] == 0
    assert run(target, "exchange", "import", str(bundle), "--dry-run", installed=True)[1]["result"]["applicable"]
    assert run(target, "session", "list")[1]["result"] == []
    assert run(target, "exchange", "import", str(bundle), installed=True)[0] == 0
    assert run(target, "submit", "-", request=request)[1] == original
    assert run(target, "exchange", "import", str(bundle))[1]["result"]["counts"]["sessions"] == {"insert": 0, "noop": 1}
    bundle.write_text('{"private literal":"synthetic"}\n', encoding="utf-8")
    code, report = run(target, "exchange", "import", str(bundle), "--dry-run")
    assert code == 3 and not report["result"]["applicable"] and "private literal" not in json.dumps(report)
    assert run(target, "exchange", "export", str(bundle), "--subtree")[0] == 2


def synchronize(values):
    """Keep storage columns/derived rows coherent so tests reach domain rules."""
    from life_os.snapshots import COLUMNS

    values["receipts"] = []
    values["session_intervals"], values["milestone_task_links"], values["outcome_links"] = [], [], []
    for table in (t for t in values if t.endswith("_revisions") and t != "module_config_revisions"):
        for row in values[table]:
            record = row["record"]
            for key in COLUMNS[table]:
                if key != "record":
                    row[key] = record[key]
            if table == "session_revisions":
                values["session_intervals"].extend({"session_id": row["session_id"], "revision": row["revision"], "position": index,
                    "start_at": item["start"]["at"], "end_at": item["end"]["at"] if item["end"] else None, "record": item}
                    for index, item in enumerate(record["intervals"]))
            elif table == "milestone_revisions":
                values["milestone_task_links"].extend({"milestone_id": row["milestone_id"], "revision": row["revision"], "module_id": row["module_id"], "task_id": tid}
                    for tid in record["task_ids"])
            elif table == "outcome_revisions":
                values["outcome_links"].append({k: record[k] for k in COLUMNS["outcome_links"]})
    for identity in values["sessions"]:
        last = max((r for r in values["session_revisions"] if r["session_id"] == identity["session_id"]), key=lambda r: r["revision"])
        identity["workflow_status"] = last["workflow_status"]


@pytest.mark.parametrize("kind", ["activity", "metric", "task", "milestone", "session", "outcome"])
def test_self_consistent_changed_verified_revision_is_rejected(populated, tmp_path, kind):
    values = rows(populated[0])
    module = populated[1][2]
    record = next(r["record"] for r in values[kind + "_revisions"] if r["module_id"] == module and r["revision"] == 2)
    record.update(evidence_status="verified", verification=verification(2), confirmation=None)
    if kind == "metric":
        record["value"] = 9.0  # Original fixture revision was an unchanged re-verification.
    synchronize(values)
    rejected(fresh(tmp_path), write_bundle(tmp_path / "changed-verified.jsonl", values))


@pytest.mark.parametrize("case", ["module-cycle", "config-gap", "record-gap", "stable-module", "stable-definition", "stable-created", "stable-defaults",
    "reason", "source", "workflow-feedback", "session-initial-paused", "session-metadata-time", "session-reopen", "interval-negative", "interval-overlap",
    "duration", "open-middle", "action-before-end", "cross-module-task", "cross-module-outcome", "missing-identity"])
def test_self_consistent_illegal_domain_snapshot(populated, tmp_path, case):
    from life_os.domain import session_duration

    values, world = rows(populated[0]), populated[1]
    own = lambda kind: [r["record"] for r in values[kind + "_revisions"] if r["module_id"] == world[2]]
    session = next(r for r in own("session") if r["revision"] == 2)
    if case == "module-cycle":
        parent = next(r for r in values["modules"] if r["id"] == world[1])
        parent["parent_id"] = world[2]
    elif case == "config-gap":
        values["module_config_revisions"] = [r for r in values["module_config_revisions"] if not (r["module_id"] == world[2] and r["revision"] == 1)]
    elif case == "record-gap":
        own_event = own("activity")[0]["event_id"]
        values["activity_revisions"] = [r for r in values["activity_revisions"] if not (r["event_id"] == own_event and r["revision"] == 1)]
    elif case in ("stable-module", "stable-definition"):
        record = next(r for r in own("activity") if r["revision"] == 2)
        record["module_id" if case == "stable-module" else "event_type_id"] = world[1] if case == "stable-module" else str(uuid4())
    elif case in ("stable-created", "stable-defaults", "reason", "source", "workflow-feedback"):
        record = next(r for r in own("task") if r["revision"] == 2)
        if case == "stable-created":
            record["created_at"] = "2020-01-01T00:00:00Z"
        elif case == "stable-defaults":
            record["defaults_revision"] = None
        elif case == "reason":
            record["update_reason"] = None
        elif case == "source":
            record["provenance"]["source_ref"] = None
        else:
            record["workflow_status"] = "done"
    elif case == "session-initial-paused":
        record = next(r for r in own("session") if r["revision"] == 1)
        record.update(workflow_status="paused", has_open_interval=False)
        record["intervals"][0]["end"] = copy.deepcopy(record["intervals"][0]["start"])
    elif case == "session-metadata-time":
        session["title"] = "synthetic simultaneous metadata edit"
    elif case == "session-reopen":
        record = next(r for r in own("session") if r["revision"] == 5)
        record.update(workflow_status="running", has_open_interval=True)
        record["intervals"][-1]["end"] = None
        record["last_action"] = copy.deepcopy(record["intervals"][-1]["start"])
        record["closed_duration_microseconds"] = session_duration(record["intervals"])
    elif case in ("interval-negative", "interval-overlap", "duration", "open-middle", "action-before-end"):
        record = next(r for r in own("session") if r["revision"] == 4)
        if case == "interval-negative":
            record["intervals"][0]["end"]["at"] = "2025-01-01T00:00:00Z"
        elif case == "interval-overlap":
            record["intervals"][-1]["start"] = copy.deepcopy(record["intervals"][0]["start"])
        elif case == "duration":
            record["closed_duration_microseconds"] += 1
        elif case == "open-middle":
            record["intervals"][0]["end"] = None
        else:
            record["last_action"]["at"] = "2025-01-01T00:00:00Z"
        if case != "duration":
            record["closed_duration_microseconds"] = session_duration(record["intervals"])
    elif case == "cross-module-task":
        foreign_task = next(r["task_id"] for r in values["tasks"] if r["module_id"] != world[2])
        session["task_id"] = foreign_task
    elif case == "cross-module-outcome":
        foreign = next(r for r in values["task_revisions"] if r["module_id"] != world[2])
        record = own("outcome")[0]
        record.update(task_id=foreign["task_id"], task_revision=foreign["revision"])
    elif case == "missing-identity":
        values["tasks"].clear()
    synchronize(values)
    rejected(fresh(tmp_path), write_bundle(tmp_path / "semantic-invalid.jsonl", values))


@pytest.mark.parametrize("kind", ["activity", "metric"])
def test_existing_equal_number_int_float_verification_roundtrip(tmp_path, kind):
    db = fresh(tmp_path, "number-source")
    mid = mutate(db, "create", name="synthetic number", parent_id=None)["id"]
    config = definitions()
    mutate(db, "configure", module_id=mid, config=config)
    world = db, None, mid, config
    request = activity(world, fields={"number": 1, "integer": 1, "boolean": False, "text": "synthetic"}, evidence_status="verified", verification=verification(1)) if kind == "activity" else metric(world, value=1, evidence_status="verified", verification=verification(1))
    first = submit(db, request)["result"]
    changes = {"fields": {**first["fields"], "number": 1.0}} if kind == "activity" else {"value": 1.0}
    submit(db, correct(first, kind, **changes, verification=verification(2)))
    bundle = tmp_path / "equal-numbers.jsonl"
    exchange.export_bundle(db, bundle)
    target = fresh(tmp_path, "number-target")
    exchange.import_bundle(target, bundle)
    assert semantic(target) == semantic(db)
    values = rows(db)
    record = values[kind + "_revisions"][0]["record"]
    if kind == "activity":
        record["fields"]["number"] = 1.0
    else:
        record["value"] = 1.0
    # Both snapshots valid, but the existing PK has different scalar content.
    values["receipts"] = []
    rejected(target, write_bundle(tmp_path / "number-conflict.jsonl", values), "CONFLICT")


@pytest.mark.parametrize("failure", ["write", "flush", "close"])
@pytest.mark.parametrize("replace", [False, True])
def test_file_stream_failures_before_publication(tmp_path, monkeypatch, failure, replace):
    path = tmp_path / "stream.jsonl"
    if replace:
        path.write_bytes(b"old synthetic backup")
    original = exchange.tempfile.NamedTemporaryFile

    class Stream:
        def __init__(self, stream):
            self.stream, self.name = stream, stream.name

        def __getattr__(self, key):
            return getattr(self.stream, key)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.stream.close()
            if failure == "close":
                raise OSError("synthetic close fault")

        def write(self, content):
            if failure == "write":
                self.stream.write(content[:3])
                raise OSError("synthetic partial write fault")
            return self.stream.write(content)

        def flush(self):
            if failure == "flush":
                raise OSError("synthetic flush fault")
            self.stream.flush()

    monkeypatch.setattr(exchange.tempfile, "NamedTemporaryFile", lambda **kw: Stream(original(**kw)))
    with pytest.raises(OSError):
        exchange.publish(path, [{"synthetic": 1}], replace=replace)
    assert path.read_bytes() == b"old synthetic backup" if replace else not path.exists()
    assert not list(tmp_path.glob(".life-os-exchange-*"))


def test_successful_publication_cleanup_failure_still_success(tmp_path, monkeypatch):
    path = tmp_path / "cleanup.jsonl"
    original = Path.unlink

    def deny_temporary(self, **kwargs):
        if self.name.startswith(".life-os-exchange-"):
            raise PermissionError("synthetic denied cleanup")
        return original(self, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", deny_temporary)
        exchange.publish(path, [{"synthetic": True}], replace=False)
    assert path.read_text(encoding="utf-8") == '{"synthetic":true}\n'
    for leftover in tmp_path.glob(".life-os-exchange-*"):
        leftover.unlink()


def test_missing_source_and_deep_json_are_redacted(tmp_path):
    target = fresh(tmp_path)
    rejected(target, tmp_path / "missing.jsonl", "NOT_FOUND")
    path = tmp_path / "deep.jsonl"
    path.write_text("[" * 20000 + "0" + "]" * 20000, encoding="utf-8")
    rejected(target, path)


def test_incompatible_historical_and_immutable_receipts(populated, tmp_path):
    values = rows(populated[0])
    module_receipt = next(r for r in values["receipts"] if "id" in r["response"]["result"])
    module_receipt["response"]["result"]["parent_id"] = module_receipt["response"]["result"]["id"]
    target = fresh(tmp_path)
    rejected(target, write_bundle(tmp_path / "self-parent.jsonl", values))
    values = rows(populated[0])
    record_receipt = next(r for r in values["receipts"] if "task_id" in r["response"]["result"] and "planned_duration_minutes" in r["response"]["result"])
    record_receipt["response"]["result"] = copy.deepcopy(next(r for r in values["receipts"] if "id" in r["response"]["result"])["response"]["result"])
    rejected(target, write_bundle(tmp_path / "wrong-result.jsonl", values))


def test_explicit_init_required_and_empty_store_bundle(tmp_path):
    from test_m2 import m1_fixture

    source = fresh(tmp_path, "empty-source")
    path = tmp_path / "empty.jsonl"
    exchange.export_bundle(source, path)
    target = fresh(tmp_path, "empty-target")
    assert exchange.import_bundle(target, path)["result"]["applicable"]
    old = tmp_path / "old.sqlite3"
    m1_fixture(old)
    result = exchange.import_bundle(old, path, dry_run=True)["result"]
    assert not result["applicable"] and result["issues"][0]["code"] == "DATABASE_NOT_INITIALIZED"
    with sqlite3.connect(old) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1


@pytest.mark.parametrize("subtree", [False, True])
def test_scope_excludes_ancestor_facts_and_unselected_descendants(tmp_path, subtree):
    source = fresh(tmp_path, "scope-boundary")
    root = mutate(source, "create", name="synthetic root", parent_id=None)["id"]
    child = mutate(source, "create", name="synthetic child", parent_id=root)["id"]
    grandchild = mutate(source, "create", name="synthetic grandchild", parent_id=child)["id"]
    for mid in (root, child, grandchild):
        mutate(source, "configure", module_id=mid, config=definitions())
        submit(source, create((source, None, mid, None)))
    path = tmp_path / "scope-boundary.jsonl"
    exchange.export_bundle(source, path, module_id=child, subtree=subtree)
    _, values = exchange.load_bundle(path)
    selected = {child, grandchild} if subtree else {child}
    assert {r["id"] for r in values["modules"]} == selected | {root}
    assert {r["module_id"] for r in values["task_revisions"]} == selected
    assert {r["module_id"] for r in values["module_config_revisions"]} == selected
    assert values["receipts"] == []
    target = fresh(tmp_path, "scope-boundary-target")
    exchange.import_bundle(target, path)
    assert canonical(exchange.body(rows(target))) == canonical(exchange.body(values))


def test_valid_additive_merge_and_inactive_business_admission(populated, tmp_path):
    source, world, _, _ = populated
    target = fresh(tmp_path)
    original_module = mutate(target, "create", name="synthetic existing unrelated", parent_id=None)
    path = tmp_path / "additive.jsonl"
    exchange.export_bundle(source, path)
    exchange.import_bundle(target, path)
    assert any(r["id"] == original_module["id"] for r in rows(target)["modules"])
    before = semantic(target)
    with pytest.raises(ContractError, match="inactive"):
        submit(target, outcome((target, None, world[2], None)))
    assert semantic(target) == before


def test_destination_parent_missing_symlink_and_racing_file(tmp_path, monkeypatch):
    db = fresh(tmp_path)
    with pytest.raises(ContractError) as exc:
        exchange.export_bundle(db, tmp_path / "absent" / "backup.jsonl")
    assert exc.value.code == "NOT_FOUND" and not (tmp_path / "absent").exists()
    path = tmp_path / "racing.jsonl"
    original_link = exchange.os.link

    def concurrent_destination(source, destination):
        Path(destination).write_bytes(b"synthetic concurrent file")
        original_link(source, destination)

    monkeypatch.setattr(exchange.os, "link", concurrent_destination)
    with pytest.raises(ContractError) as exc:
        exchange.export_bundle(db, path)
    assert exc.value.code == "CONFLICT" and path.read_bytes() == b"synthetic concurrent file"
    assert not list(tmp_path.glob(".life-os-exchange-*"))
    # Windows without symlink privileges still exercises rejection via the path
    # predicate; publication is never reached for a reported symlink.
    original_symlink = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == path or original_symlink(self))
    with pytest.raises(ContractError, match="symlink"):
        exchange.export_bundle(db, path, replace=True)


@pytest.mark.parametrize("case", ["blank-line", "duplicate-body-key", "unknown-table", "count", "scope-receipts", "unknown-scope-field", "nonfinite"])
def test_bundle_container_validation(tmp_path, case):
    db = fresh(tmp_path, "container-source")
    mutate(db, "create", name="synthetic", parent_id=None)
    path = tmp_path / "container.jsonl"
    exchange.export_bundle(db, path)
    content = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    if case == "blank-line":
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    elif case == "duplicate-body-key":
        path.write_text(canonical(content[0]) + '\n{"table":"modules","table":"modules","row":{}}\n', encoding="utf-8")
    elif case == "nonfinite":
        path.write_text(canonical(content[0]) + '\n{"table":"modules","row":{"name":1e999}}\n', encoding="utf-8")
    else:
        if case == "unknown-table":
            content[1]["table"] = "modules; DROP TABLE modules"
        elif case == "count":
            content[0]["manifest"]["counts"]["modules"] = True
        elif case == "scope-receipts":
            content[0]["manifest"].update(kind="scope", scope={"module_id": content[1]["row"]["id"], "subtree": False})
        else:
            content[0]["manifest"]["scope"]["extra"] = "unknown"
        content[0]["manifest"]["sha256"] = exchange.digest(content[1:])
        path.write_text("\n".join(map(canonical, content)) + "\n", encoding="utf-8")
    rejected(fresh(tmp_path, "container-target"), path)
