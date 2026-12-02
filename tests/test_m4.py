"""M4 acceptance. Every store and record is temporary and synthetic."""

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
from test_m2 import m1_fixture
from test_m3 import (activity, confirmation, correct, envelope, frozen_m2, metric,
                     mutate, submit, verification, definitions)


OLD_TABLES = ("modules", "module_config_revisions", "activity_revisions", "metric_revisions", "receipts")
NEW_TABLES = ("tasks", "task_revisions", "milestone_revisions", "milestone_task_links")


@pytest.fixture
def world(tmp_path):
    db = tmp_path / "m4.synthetic.sqlite3"
    storage.initialize(db)
    parent = mutate(db, "create", name="synthetic parent", parent_id=None)["id"]
    module = mutate(db, "create", name="synthetic child", parent_id=parent)["id"]
    config = definitions()
    config["task_defaults"] = {"title_hint": "合成默认任务", "planned_duration_minutes": 25}
    mutate(db, "configure", module_id=module, config=config)
    return db, parent, module, config


def create(world, kind="task", **changes):
    payload = {"module_id": world[2], "title": "合成计划", "evidence_status": "unknown"}
    payload.update(changes)
    return envelope(kind + ".create", payload)


def update(record, kind="task", **changes):
    fields = ("title", "due_at", "workflow_status", "completion_status", "evidence_status", "confirmation", "verification")
    payload = {key: copy.deepcopy(record[key]) for key in fields}
    payload.update({kind + "_id": record[kind + "_id"], "expected_revision": record["revision"], "reason": "synthetic update"})
    if kind == "task":
        payload["planned_duration_minutes"] = record["planned_duration_minutes"]
    else:
        payload["task_ids"] = record["task_ids"].copy()
    payload.update(changes)
    return envelope(kind + ".update", payload, "synthetic:explicit-update")


def records(db, kind="task", **filters):
    return service.list_intentions(db, kind, **filters)["result"]


def snapshot(db):
    with sqlite3.connect(db) as conn:
        return tuple(conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall() for table in (*OLD_TABLES, *NEW_TABLES))


def reject(db, request, code=None):
    before = snapshot(db)
    with pytest.raises((ContractError, ValidationError, ValueError)) as exc:
        submit(db, request)
    if code:
        assert isinstance(exc.value, ContractError) and exc.value.code == code
    assert snapshot(db) == before


@pytest.mark.parametrize("kind", ["task", "milestone"])
def test_no_deadline_unknown_and_explicit_incomplete(world, kind):
    db = world[0]
    request = create(world, kind)
    original = submit(db, request)["result"]
    assert original["due_at"] is None and original["workflow_status"] == "todo"
    assert original["completion_status"] == "unknown" and original["evidence_status"] == "unknown"
    assert original["revision"] == 1 and original["previous_revision"] is None
    incomplete = submit(db, update(original, kind, workflow_status="in_progress", completion_status="incomplete",
                                  evidence_status="confirmed", confirmation=confirmation()))["result"]
    assert incomplete["completion_status"] == "incomplete" and incomplete["evidence_status"] == "confirmed"
    cancelled = submit(db, update(incomplete, kind, workflow_status="cancelled"))["result"]
    assert cancelled["completion_status"] == "incomplete"
    done = submit(db, update(cancelled, kind, workflow_status="done", completion_status="complete"))["result"]
    assert done["workflow_status"] == "done" and done["completion_status"] == "complete"
    reopened = submit(db, update(done, kind, workflow_status="todo", completion_status="unknown"))["result"]
    assert reopened["created_at"] == original["created_at"]
    assert records(db, kind) == [reopened]
    assert records(db, kind, history=True) == [original, incomplete, cancelled, done, reopened]
    unknown_cancelled = submit(db, create(world, kind, workflow_status="cancelled"))["result"]
    assert unknown_cancelled["completion_status"] == "unknown"


@pytest.mark.parametrize("kind", ["task", "milestone"])
@pytest.mark.parametrize("workflow", ["todo", "in_progress", "done", "cancelled"])
@pytest.mark.parametrize("completion", ["unknown", "complete", "incomplete"])
def test_every_state_pair_create_and_update_atomic(world, kind, workflow, completion):
    db = world[0]
    original = submit(db, create(world, kind))["result"]
    requests = [create(world, kind, workflow_status=workflow, completion_status=completion),
                update(original, kind, workflow_status=workflow, completion_status=completion)]
    for request in requests:
        if (workflow == "done") == (completion == "complete"):
            result = submit(db, request)["result"]
            assert (result["workflow_status"], result["completion_status"]) == (workflow, completion)
        else:
            reject(db, request)


@pytest.mark.parametrize("kind", ["task", "milestone"])
def test_deadline_change_clear_strict_boundary_and_full_update(world, kind):
    db = world[0]
    original = submit(db, create(world, kind, due_at="2026-02-03T08:00:00+08:00"))["result"]
    assert original["due_at"] == "2026-02-03T00:00:00Z"
    cleared = submit(db, update(original, kind, due_at=None))["result"]
    assert cleared["due_at"] is None
    for changes in ({"title": " "}, {"title": None}, {"title": "x" * 121}, {"due_at": "2026-01-01T00:00:00"},
                    {"due_at": 1}, {"workflow_status": "failed"}, {"completion_status": None}, {"extra": "bad"}):
        reject(db, create(world, kind, **changes))
    required = ["title", "due_at", "workflow_status", "completion_status", "evidence_status", "reason", "expected_revision",
                "planned_duration_minutes" if kind == "task" else "task_ids"]
    for field in required:
        request = update(cleared, kind)
        del request["payload"][field]
        reject(db, request)
    for changes in ({"expected_revision": True}, {"expected_revision": 1.0}, {"expected_revision": 0},
                    {"expected_revision": 1}, {kind + "_id": str(uuid4())}, {"module_id": world[1]}):
        reject(db, update(cleared, kind, **changes))


def test_default_selection_overrides_null_and_no_implicit_tasks(world):
    db, parent, module, config = world
    assert records(db) == []
    request = create(world, defaults_revision=1)
    del request["payload"]["title"]
    defaulted = submit(db, request)["result"]
    assert (defaulted["title"], defaulted["planned_duration_minutes"], defaulted["defaults_revision"]) == ("合成默认任务", 25, 1)
    suppressed = create(world, defaults_revision=1, title="explicit", planned_duration_minutes=None)
    explicit = submit(db, suppressed)["result"]
    assert explicit["title"] == "explicit" and explicit["planned_duration_minutes"] is None
    overridden = submit(db, create(world, defaults_revision=1, planned_duration_minutes=10))["result"]
    assert overridden["planned_duration_minutes"] == 10
    plain = submit(db, create(world))["result"]
    assert plain["defaults_revision"] is None and plain["planned_duration_minutes"] is None
    changed = copy.deepcopy(config)
    changed["task_defaults"] = {"title_hint": "changed", "planned_duration_minutes": 60}
    mutate(db, "configure", module_id=module, config=changed)
    assert len(records(db)) == 4 and records(db, record_id=defaulted["task_id"]) == [defaulted]
    retained = copy.deepcopy(request)
    retained["command_id"] = str(uuid4())
    assert submit(db, retained)["result"]["title"] == "合成默认任务"
    revised = submit(db, update(defaulted, title="edited", planned_duration_minutes=5))["result"]
    assert revised["defaults_revision"] == 1
    reject(db, update(revised, defaults_revision=2))
    no_title = create(world)
    del no_title["payload"]["title"]
    reject(db, no_title, "VALIDATION_ERROR")
    mutate(db, "configure", module_id=parent, config=config)
    no_title["payload"]["module_id"] = mutate(db, "create", name="no inherited defaults", parent_id=parent)["id"]
    no_title["payload"]["defaults_revision"] = 1
    reject(db, no_title, "NOT_FOUND")
    mutate(db, "configure", module_id=module, config={})
    reject(db, create(world, defaults_revision=3), "VALIDATION_ERROR")
    reject(db, create(world, defaults_revision=999), "NOT_FOUND")
    for changes in ({"defaults_revision": True}, {"defaults_revision": 1.0}, {"defaults_revision": 0},
                    {"planned_duration_minutes": True}, {"planned_duration_minutes": 1.0},
                    {"planned_duration_minutes": 0}, {"planned_duration_minutes": "25"}, {"title": None}):
        reject(db, create(world, **changes))
    config["task_defaults"]["title_hint"] = None
    mutate(db, "configure", module_id=module, config=config)
    missing_title = create(world, defaults_revision=4)
    del missing_title["payload"]["title"]
    reject(db, missing_title, "VALIDATION_ERROR")


def test_default_omission_is_part_of_idempotency(world):
    db = world[0]
    request = create(world, defaults_revision=1)
    saved = submit(db, request)
    changed = copy.deepcopy(request)
    changed["payload"]["planned_duration_minutes"] = None
    reject(db, changed, "CONFLICT")
    assert submit(db, request) == saved


@pytest.mark.parametrize("kind", ["task", "milestone"])
@pytest.mark.parametrize("is_update", [False, True])
def test_every_command_original_receipt_retry_and_changed_input_conflict(world, kind, is_update):
    db = world[0]
    request = create(world, kind)
    if is_update:
        request = update(submit(db, request)["result"], kind, completion_status="incomplete")
    response = submit(db, request)
    # Later revision and inactive ancestry must not affect the original receipt.
    submit(db, update(response["result"], kind, workflow_status="cancelled"))
    mutate(db, "archive", module_id=world[1])
    assert submit(db, request) == response
    changed = copy.deepcopy(request)
    changed["payload"]["title"] = "different synthetic title"
    reject(db, changed, "CONFLICT")


def test_links_are_explicit_stable_same_module_and_do_not_complete(world):
    db = world[0]
    task = submit(db, create(world))["result"]
    second = submit(db, create(world))["result"]
    request = create(world, "milestone", task_ids=[task["task_id"], second["task_id"]])
    checkpoint = submit(db, request)["result"]
    assert checkpoint["task_ids"] == sorted([task["task_id"], second["task_id"]])
    reordered = copy.deepcopy(request)
    reordered["payload"]["task_ids"].reverse()
    assert submit(db, reordered)["result"] == checkpoint
    submit(db, update(task, workflow_status="done", completion_status="complete"))
    assert records(db, "milestone") == [checkpoint] and checkpoint["completion_status"] == "unknown"
    # M3 observations and completion assertions have no task/milestone side effects.
    before = records(db), records(db, "milestone")
    submit(db, activity(world, completion_status="complete"))
    submit(db, metric(world))
    assert (records(db), records(db, "milestone")) == before
    unlinked = submit(db, update(checkpoint, "milestone", task_ids=[]))["result"]
    assert unlinked["task_ids"] == []
    assert records(db, "milestone", history=True) == [checkpoint, unlinked]
    with storage.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM milestone_task_links WHERE revision = 1").fetchone()[0] == 2
    missing = str(uuid4())
    other = submit(db, create(world, module_id=world[1]))["result"]["task_id"]
    for links, code in (([missing], "NOT_FOUND"), ([other], "CONFLICT"),
                        ([task["task_id"], task["task_id"]], None), (["bad"], None), ([None], None), (None, None)):
        reject(db, create(world, "milestone", task_ids=links), code)
        reject(db, update(unlinked, "milestone", task_ids=links), code)


@pytest.mark.parametrize("kind", ["task", "milestone"])
@pytest.mark.parametrize("target", ["self", "ancestor"])
@pytest.mark.parametrize("operation", ["disable", "archive"])
def test_inactive_blocks_every_revision_but_history_and_retries_survive(world, kind, target, operation):
    db = world[0]
    task = submit(db, create(world))["result"]
    request = create(world, kind, **({"task_ids": [task["task_id"]]} if kind == "milestone" else {}))
    original = submit(db, request)["result"]
    updated_request = update(original, kind, due_at="2026-02-01T00:00:00Z")
    revised = submit(db, updated_request)["result"]
    mutate(db, operation, module_id=world[2] if target == "self" else world[1])
    reject(db, create(world, kind), "CONFLICT")
    for changes in ({"workflow_status": "cancelled"}, {"completion_status": "incomplete"},
                    {"workflow_status": "done", "completion_status": "complete"},
                    {"evidence_status": "confirmed", "confirmation": confirmation()},
                    *([{"task_ids": []}, {"task_ids": [task["task_id"]]}] if kind == "milestone" else [{"title": "changed"}])):
        reject(db, update(revised, kind, **changes), "CONFLICT")
    assert records(db, kind, record_id=original[kind + "_id"], history=True) == [original, revised]
    assert submit(db, request)["result"] == original
    assert submit(db, updated_request)["result"] == revised
    mutate(db, "enable" if operation == "disable" else "restore", module_id=world[2] if target == "self" else world[1])
    submit(db, update(revised, kind, workflow_status="cancelled"))


@pytest.mark.parametrize("kind", ["task", "milestone"])
def test_evidence_history_invalidation_reverification_sources_and_conflicts(world, kind):
    db = world[0]
    original_request = create(world, kind, evidence_status="verified", verification=verification(1))
    original = submit(db, original_request)["result"]
    changed = {"title": "changed"}
    reject(db, update(original, kind, **changed, verification=verification(2)), "VALIDATION_ERROR")
    replacement = update(original, kind, **changed, evidence_status="unverified", verification=None)
    revised = submit(db, replacement)["result"]
    assert revised["verification"] is None
    reverified = submit(db, update(revised, kind, evidence_status="verified", verification=verification(3)))["result"]
    assert reverified["verification"]["content_revision"] == 3
    assert records(db, kind, history=True) == [original, revised, reverified]
    reject(db, update(original, kind, evidence_status="unknown", verification=None), "CONFLICT")
    for key, value in (("reason", " "), ("expected_revision", 0)):
        reject(db, update(reverified, kind, **{key: value}))
    for source in (None, " "):
        request = update(reverified, kind, verification=verification(4))
        request["provenance"]["source_ref"] = source
        reject(db, request, "VALIDATION_ERROR")
    changed_request = copy.deepcopy(replacement)
    changed_request["payload"]["title"] = "different input"
    reject(db, changed_request, "CONFLICT")
    assert submit(db, replacement)["result"] == revised
    for changes in ({"evidence_status": "confirmed"}, {"evidence_status": "verified"},
                    {"evidence_status": "unknown", "confirmation": confirmation()},
                    {"evidence_status": "unknown", "verification": verification(1)},
                    {"evidence_status": "verified", "verification": verification(2)}, {"evidence_status": "unverified"}):
        reject(db, create(world, kind, **changes))
    for key in ("actor", "client_id", "source_ref"):
        request = create(world, kind)
        request["provenance"][key] = " "
        reject(db, request, "VALIDATION_ERROR")


@pytest.mark.parametrize("kind,changes", [
    ("task", {"due_at": "2026-02-01T00:00:00Z"}), ("task", {"planned_duration_minutes": 5}),
    ("task", {"completion_status": "incomplete"}), ("task", {"workflow_status": "in_progress"}),
    ("milestone", {"due_at": "2026-02-01T00:00:00Z"}), ("milestone", {"completion_status": "incomplete"}),
    ("milestone", {"workflow_status": "cancelled"}),
])
def test_all_changed_facts_reject_verified(world, kind, changes):
    original = submit(world[0], create(world, kind, evidence_status="verified", verification=verification(1)))["result"]
    reject(world[0], update(original, kind, **changes, verification=verification(2)), "VALIDATION_ERROR")


def test_link_change_rejects_verified_and_completion_does_not_invalidate_milestone(world):
    db = world[0]
    task = submit(db, create(world))["result"]
    milestone = submit(db, create(world, "milestone", evidence_status="verified", verification=verification(1)))["result"]
    reject(db, update(milestone, "milestone", task_ids=[task["task_id"]], verification=verification(2)), "VALIDATION_ERROR")
    linked = submit(db, update(milestone, "milestone", task_ids=[task["task_id"]], evidence_status="unknown", verification=None))["result"]
    verified = submit(db, update(linked, "milestone", evidence_status="verified", verification=verification(3)))["result"]
    submit(db, update(task, workflow_status="done", completion_status="complete"))
    assert records(db, "milestone") == [verified]


@pytest.mark.parametrize("kind", ["task", "milestone"])
@pytest.mark.parametrize("is_update", [False, True])
@pytest.mark.parametrize("failure", ["business", "receipt"])
def test_business_and_receipt_failure_atomic_rollback(world, kind, is_update, failure):
    db = world[0]
    request = create(world, kind)
    if kind == "milestone":
        request["payload"]["task_ids"] = [submit(db, create(world))["result"]["task_id"]]
    if is_update:
        request = update(submit(db, request)["result"], kind, workflow_status="done", completion_status="complete")
    target = "receipts" if failure == "receipt" else kind + "_revisions"
    before = snapshot(db)
    with sqlite3.connect(db) as conn:
        conn.execute(f"CREATE TRIGGER synthetic_failure BEFORE INSERT ON {target} BEGIN SELECT RAISE(ABORT, 'synthetic'); END")
    with pytest.raises(sqlite3.IntegrityError):
        submit(db, request)
    assert snapshot(db) == before
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TRIGGER synthetic_failure")
    result = submit(db, request)
    assert submit(db, request) == result


@pytest.mark.parametrize("is_update", [False, True])
def test_partial_link_write_failure_rolls_back_revision_links_and_receipt(world, is_update):
    db = world[0]
    task_ids = sorted(submit(db, create(world))["result"]["task_id"] for _ in range(2))
    request = create(world, "milestone", task_ids=task_ids)
    if is_update:
        original = submit(db, create(world, "milestone"))["result"]
        request = update(original, "milestone", task_ids=task_ids)
    before = snapshot(db)
    with sqlite3.connect(db) as conn:
        conn.execute(f"CREATE TRIGGER synthetic_failure BEFORE INSERT ON milestone_task_links WHEN NEW.task_id = '{task_ids[1]}' BEGIN SELECT RAISE(ABORT, 'synthetic second link'); END")
    with pytest.raises(sqlite3.IntegrityError):
        submit(db, request)
    assert snapshot(db) == before
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TRIGGER synthetic_failure")
    result = submit(db, request)
    assert submit(db, request) == result


def test_task_identity_insert_failure(world):
    db = world[0]
    before = snapshot(db)
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TRIGGER synthetic_failure BEFORE INSERT ON tasks BEGIN SELECT RAISE(ABORT, 'synthetic'); END")
    with pytest.raises(sqlite3.IntegrityError):
        submit(db, create(world))
    assert snapshot(db) == before


@pytest.mark.parametrize("kind", ["task", "milestone"])
def test_queries_filters_order_history_missing_and_no_receipts(world, kind, monkeypatch):
    db = world[0]
    monkeypatch.setattr(service, "now", lambda: "2026-02-01T00:00:00Z")
    a = submit(db, create(world, kind))["result"]
    b = submit(db, create(world, kind))["result"]
    revised = submit(db, update(a, kind, completion_status="incomplete"))["result"]
    before = snapshot(db)
    assert records(db, kind) == sorted([revised, b], key=lambda item: item[kind + "_id"])
    assert records(db, kind, module_id=world[2], record_id=a[kind + "_id"], history=True) == [a, revised]
    assert records(db, kind, module_id=world[1]) == []
    assert records(db, kind, module_id=world[1], record_id=a[kind + "_id"]) == []
    assert snapshot(db) == before
    for filters in ({"module_id": str(uuid4())}, {"record_id": str(uuid4())}):
        with pytest.raises(ContractError) as exc:
            records(db, kind, **filters)
        assert exc.value.code == "NOT_FOUND"


@pytest.mark.parametrize("kind", ["task", "milestone"])
def test_sql_constraints_enforce_pair_predecessor_and_same_module_links(world, kind):
    db = world[0]
    task = submit(db, create(world))["result"]
    original = submit(db, create(world, kind))["result"]
    revised = submit(db, update(original, kind))["result"]
    with storage.connect(db) as conn:
        for assignment in ("workflow_status = 'done'", "completion_status = 'complete'", "completion_status = NULL",
                           "previous_revision = NULL"):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(f"UPDATE {kind}_revisions SET {assignment} WHERE {kind}_id = ? AND revision = 2", (revised[kind + "_id"],))
        if kind == "milestone":
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO milestone_task_links VALUES (?, 2, ?, ?)", (revised["milestone_id"], world[1], task["task_id"]))
    assert records(db, kind, record_id=original[kind + "_id"], history=True) == [original, revised]


def frozen_m3(path):
    """Frozen schema-3 SQL with revisions, pinned links and independent old receipts."""
    configure_request, configure_response, module, config = frozen_m2(path)
    timestamp = "2026-01-01T00:00:00Z"
    event_id, observation_id = str(uuid4()), str(uuid4())
    pairs = [(configure_request, configure_response)]
    with sqlite3.connect(path) as conn:
        conn.execute("""CREATE TABLE activity_revisions (
            event_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0), previous_revision INTEGER,
            module_id TEXT NOT NULL, definition_revision INTEGER NOT NULL, record TEXT NOT NULL, recorded_at TEXT NOT NULL,
            PRIMARY KEY(event_id, revision), UNIQUE(event_id, revision, module_id),
            FOREIGN KEY(module_id, definition_revision) REFERENCES module_config_revisions(module_id, revision),
            FOREIGN KEY(event_id, previous_revision) REFERENCES activity_revisions(event_id, revision),
            CHECK((revision = 1 AND previous_revision IS NULL) OR
                  (revision > 1 AND previous_revision IS NOT NULL AND previous_revision = revision - 1)))""")
        conn.execute("CREATE INDEX activities_module ON activity_revisions(module_id, recorded_at)")
        conn.execute("""CREATE TABLE metric_revisions (
            observation_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0), previous_revision INTEGER,
            module_id TEXT NOT NULL, definition_revision INTEGER NOT NULL, event_id TEXT, event_revision INTEGER,
            record TEXT NOT NULL, recorded_at TEXT NOT NULL, PRIMARY KEY(observation_id, revision),
            FOREIGN KEY(module_id, definition_revision) REFERENCES module_config_revisions(module_id, revision),
            FOREIGN KEY(observation_id, previous_revision) REFERENCES metric_revisions(observation_id, revision),
            FOREIGN KEY(event_id, event_revision, module_id) REFERENCES activity_revisions(event_id, revision, module_id),
            CHECK((event_id IS NULL AND event_revision IS NULL) OR (event_id IS NOT NULL AND event_revision IS NOT NULL)),
            CHECK((revision = 1 AND previous_revision IS NULL) OR
                  (revision > 1 AND previous_revision IS NOT NULL AND previous_revision = revision - 1)))""")
        conn.execute("CREATE INDEX metrics_module ON metric_revisions(module_id, recorded_at)")
        for kind in ("activity", "metric"):
            id_key, definition_key, definition_list = (("event_id", "event_type_id", "event_types") if kind == "activity"
                                                       else ("observation_id", "metric_id", "metrics"))
            record_id = event_id if kind == "activity" else observation_id
            for revision in (1, 2):
                content = {"occurred_at": None, "source_timezone": None, "evidence_status": "unknown",
                           "confirmation": None, "verification": None}
                if kind == "activity":
                    content.update(fields={"number": 2.5, "integer": revision, "boolean": False, "text": "synthetic"}, completion_status="unknown")
                else:
                    content.update(value=2.5 + revision, unit="items", event_id=event_id, event_revision=revision)
                identity = {"module_id": module, definition_key: config[definition_list][0]["id"], "definition_revision": 1}
                payload = dict(content)
                payload.update(identity if revision == 1 else {id_key: record_id, "expected_revision": 1, "reason": "synthetic correction"})
                request = envelope(kind + (".record" if revision == 1 else ".correct"), payload,
                                   None if revision == 1 else "synthetic:correction")
                record = {"schema_version": 1, id_key: record_id, **identity, **content, "occurred_offset": None,
                          "revision": revision, "previous_revision": None if revision == 1 else 1,
                          "provenance": request["provenance"], "command_id": request["command_id"],
                          "recorded_at": timestamp, "correction_reason": None if revision == 1 else "synthetic correction"}
                response = {"schema_version": 1, "command_id": request["command_id"], "status": "ok", "recorded_at": timestamp, "result": record}
                canonical = json.dumps({k: v for k, v in request.items() if k != "command_id"}, sort_keys=True,
                                       separators=(",", ":"), ensure_ascii=False, allow_nan=False)
                conn.execute("INSERT INTO receipts VALUES (?, ?, ?, ?)", (request["command_id"], hashlib.sha256(canonical.encode()).hexdigest(), json.dumps(response), timestamp))
                columns = [id_key, "revision", "previous_revision", "module_id", "definition_revision"]
                if kind == "metric":
                    columns += ["event_id", "event_revision"]
                conn.execute(f"INSERT INTO {kind}_revisions VALUES ({', '.join('?' for _ in range(len(columns) + 2))})",
                             [record[k] for k in columns] + [json.dumps(record), timestamp])
                pairs.append((request, response))
        conn.execute("PRAGMA user_version = 3")
    return pairs, module


@pytest.mark.parametrize("from_version", [1, 2, 3])
def test_populated_old_upgrade_preserves_data_and_every_original_retry(tmp_path, from_version):
    db = tmp_path / "old.synthetic.sqlite3"
    if from_version == 1:
        request, response, rows, _ = m1_fixture(db)
        pairs, module = [(request, response)], rows[0][0]
    elif from_version == 2:
        request, response, module, _ = frozen_m2(db)
        pairs = [(request, response)]
    else:
        pairs, module = frozen_m3(db)
    with sqlite3.connect(db) as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        before = {table: conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall() for table in tables}
    with pytest.raises(ContractError, match="db init"):
        submit(db, pairs[0][0])
    with pytest.raises(ContractError, match="db init"):
        records(db)
    storage.initialize(db)
    storage.initialize(db)
    with storage.connect(db) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        for table, rows in before.items():
            assert list(map(tuple, conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2"))) == rows
    for request, response in pairs:
        assert submit(db, request) == response
    world = db, None, module, None
    task = submit(db, create(world))["result"]
    milestone = submit(db, create(world, "milestone", task_ids=[task["task_id"]]))["result"]
    storage.initialize(db)
    assert records(db, "milestone") == [milestone]
    for request, response in pairs:
        assert submit(db, request) == response


@pytest.mark.parametrize("from_version", [1, 2, 3])
def test_schema4_migration_failure_rolls_back_ddl_data_version(tmp_path, monkeypatch, from_version):
    db = tmp_path / "old.synthetic.sqlite3"
    {1: m1_fixture, 2: frozen_m2, 3: frozen_m3}[from_version](db)
    with sqlite3.connect(db) as conn:
        before = list(conn.iterdump())
    original = storage.connect

    def fail(*args, **kwargs):
        conn = original(*args, **kwargs)
        conn.set_authorizer(lambda action, name, *_: sqlite3.SQLITE_DENY
                            if action == sqlite3.SQLITE_CREATE_TABLE and name == "milestone_task_links" else sqlite3.SQLITE_OK)
        return conn

    monkeypatch.setattr(storage, "connect", fail)
    with pytest.raises(sqlite3.DatabaseError):
        storage.initialize(db)
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == from_version
        assert list(conn.iterdump()) == before
    monkeypatch.setattr(storage, "connect", original)
    storage.initialize(db)


def test_cli_cross_entry_points_submit_queries_errors_history_and_retry(tmp_path):
    env = dict(os.environ, LIFE_OS_DATA_DIR=str(tmp_path / "synthetic-store"), PYTHONIOENCODING="utf-8")

    def run(*args, request=None, installed=False):
        entry = [os.path.join(os.path.dirname(sys.executable), "Scripts", "life-os.exe")] if installed else [sys.executable, "-m", "life_os"]
        result = subprocess.run([*entry, "--json", *args], input=json.dumps(request) if request else None,
                                text=True, encoding="utf-8", env=env, capture_output=True)
        return result.returncode, json.loads(result.stdout), result.stderr

    assert run("task", "list")[0] == 3
    assert not (tmp_path / "synthetic-store").exists()
    assert run("db", "init")[0] == 0
    module = run("module", "create", "synthetic")[1]["result"]["id"]
    world = None, None, module, None
    request = create(world)
    original_response = run("submit", "-", request=request)[1]
    assert run("submit", "-", request=request, installed=True)[1] == original_response
    task = original_response["result"]
    milestone = run("submit", "-", request=create(world, "milestone", task_ids=[task["task_id"]]))[1]["result"]
    done = run("submit", "-", request=update(task, workflow_status="done", completion_status="complete"))[1]["result"]
    assert run("task", "list", "--task-id", task["task_id"], "--history")[1]["result"] == [task, done]
    assert run("milestone", "list", "--module-id", module, installed=True)[1]["result"] == [milestone]
    code, error, stderr = run("task", "list", "--task-id", "bad")
    assert code == 2 and error["error"]["code"] == "VALIDATION_ERROR" and stderr == ""
    assert run("milestone", "list", "--milestone-id", str(uuid4()))[0] == 3
    assert run("task", "create")[0] == 2  # no independent write shortcut
    assert run("submit", "-", request=create(world, workflow_status="done"))[0] == 2
    assert run("module", "archive", module)[0] == 0
    assert run("task", "list", installed=True)[1]["result"] == [done]
    assert run("milestone", "list", "--history")[1]["result"] == [milestone]
    assert run("submit", "-", request=request, installed=True)[1] == original_response
    assert run("submit", "-", request=update(done, workflow_status="cancelled", completion_status="unknown"))[0] == 3
