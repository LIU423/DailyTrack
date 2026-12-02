"""M5 acceptance: temporary synthetic stores and a deterministic recording clock only."""

import copy
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from life_os import service, storage
from life_os.contracts import ContractError
from test_m2 import m1_fixture
from test_m3 import confirmation, envelope, frozen_m2, mutate, submit, verification
from test_m4 import create, frozen_m3, update


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(service, "now", lambda: "2026-11-17T00:00:00Z")


@pytest.fixture
def world(tmp_path):
    db = tmp_path / "m5.synthetic.sqlite3"
    storage.initialize(db)
    parent = mutate(db, "create", name="synthetic parent", parent_id=None)["id"]
    module = mutate(db, "create", name="synthetic child", parent_id=parent)["id"]
    other = mutate(db, "create", name="synthetic other", parent_id=None)["id"]
    return db, parent, module, other


def at(minutes=0):
    return f"2026-01-01T10:{minutes:02d}:00+08:00"


def interval(start=0, end=10):
    return {"start_at": at(start), "end_at": at(end)}


def start(world, **changes):
    return envelope("session.start", {"module_id": world[2], "title": "合成会话", "action_at": at(),
                                      "evidence_status": "unknown", **changes})


def retrospective(world, **changes):
    request = start(world, **{"action_at": at(40), "workflow_status": "ended", "intervals": [interval(), interval(20, 30)], **changes})
    request["command_type"] = "session.record"
    return request


def action(record, operation, minute=10, **changes):
    return envelope("session." + operation, {"session_id": record["session_id"], "expected_revision": record["revision"],
                    "reason": "synthetic explicit action", "action_at": at(minute), "evidence_status": "unknown", **changes},
                    "synthetic:action")


def metadata(record, **changes):
    return envelope("session.update", {"session_id": record["session_id"], "expected_revision": record["revision"],
                    "reason": "synthetic metadata", "title": record["title"], "task_id": record["task_id"],
                    "planned_duration_minutes": record["planned_duration_minutes"], "evidence_status": "unknown", **changes},
                    "synthetic:metadata")


def input_intervals(record):
    def original(point):
        # Reconstruct the preserved original offset instead of changing the source assertion.
        from datetime import datetime, timezone, timedelta
        offset = point["offset"]
        sign = 1 if offset[0] == "+" else -1
        hours, minutes = map(int, offset[1:].split(":"))
        return datetime.fromisoformat(point["at"]).astimezone(timezone(sign * timedelta(hours=hours, minutes=minutes))).isoformat()
    return [{"start_at": original(i["start"]), "end_at": original(i["end"]),
             "start_timezone": i["start"]["source_timezone"], "end_timezone": i["end"]["source_timezone"]}
            for i in record["intervals"]]


def time_correction(record, **changes):
    intervals = changes.pop("intervals") if "intervals" in changes else input_intervals(record)
    request = action(record, "correct", 40, intervals=intervals)
    request["payload"].update(changes)
    return request


def outcome(world, **changes):
    return envelope("outcome.record", {"module_id": world[2], "statement": "合成成果", "evidence_status": "unknown", **changes})


def outcome_correction(record, **changes):
    keys = ("statement", "completion_status", "task_id", "task_revision", "session_id", "session_revision", "milestone_id", "milestone_revision")
    return envelope("outcome.correct", {**{k: record[k] for k in keys}, "outcome_id": record["outcome_id"],
                    "expected_revision": record["revision"], "reason": "synthetic correction", "evidence_status": "unknown", **changes},
                    "synthetic:correction")


def records(db, kind="session", **filters):
    return service.list_work_records(db, kind, **filters)["result"]


def snapshot(db):
    with sqlite3.connect(db) as conn:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {t: conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in tables}


def reject(db, request, code=None):
    before = snapshot(db)
    with pytest.raises((ContractError, ValidationError, ValueError)) as exc:
        submit(db, request)
    if code:
        assert isinstance(exc.value, ContractError) and exc.value.code == code
    assert snapshot(db) == before


def linked_world(world):
    task = submit(world[0], create(world))["result"]
    milestone = submit(world[0], create(world, "milestone", task_ids=[task["task_id"]]))["result"]
    return task, milestone


def links(task, session, milestone):
    return {"task_id": task["task_id"], "task_revision": task["revision"],
            "session_id": session["session_id"], "session_revision": session["revision"],
            "milestone_id": milestone["milestone_id"], "milestone_revision": milestone["revision"]}


def test_interruption_restart_paused_end_metadata_and_no_inference(world, monkeypatch):
    db = world[0]
    task, milestone = linked_world(world)
    request = start(world, task_id=task["task_id"])
    first_response = submit(db, request)
    first = first_response["result"]
    assert first["planned_duration_minutes"] is None and first["closed_duration_microseconds"] == 0
    assert first["created_at"] == first["recorded_at"] == "2026-11-17T00:00:00Z"
    assert first["last_action"] == {"at": "2026-01-01T02:00:00Z", "offset": "+08:00", "source_timezone": None}
    assert first["intervals"][-1]["end"] is None and first["has_open_interval"]
    paused = submit(db, action(first, "pause", 10))["result"]
    assert paused["closed_duration_microseconds"] == 600_000_000
    resumed = submit(db, action(paused, "resume", 30))["result"]
    assert resumed["closed_duration_microseconds"] == 600_000_000 and len(resumed["intervals"]) == 2
    storage.initialize(db)
    monkeypatch.setattr(service, "now", lambda: (_ for _ in ()).throw(AssertionError("read/retry must not use clock")))
    assert records(db) == [resumed]  # Reopen does not infer a break or ticking time.
    assert submit(db, request) == first_response
    monkeypatch.setattr(service, "now", lambda: "2026-11-17T01:00:00Z")
    paused2 = submit(db, action(resumed, "pause", 35))["result"]
    ended = submit(db, action(paused2, "end", 55))["result"]
    assert ended["closed_duration_microseconds"] == 900_000_000 and ended["intervals"] == paused2["intervals"]
    changed = submit(db, metadata(ended, title="合成新标题", planned_duration_minutes=90, task_id=None))["result"]
    for key in ("intervals", "last_action", "closed_duration_microseconds", "workflow_status"):
        assert changed[key] == ended[key]
    assert changed["created_at"] == first["created_at"] and changed["recorded_at"] != first["recorded_at"]
    assert records(db, history=True) == [first, paused, resumed, paused2, ended, changed]
    assert service.list_intentions(db, "task")["result"] == [task]
    assert service.list_intentions(db, "milestone")["result"] == [milestone]
    assert records(db, "outcome") == []


@pytest.mark.parametrize("state", ["running", "paused", "ended", "cancelled"])
@pytest.mark.parametrize("operation", ["pause", "resume", "end", "cancel"])
def test_complete_action_transition_matrix(world, state, operation):
    db = world[0]
    current = submit(db, start(world))["result"]
    if state != "running":
        current = submit(db, action(current, {"paused": "pause", "ended": "end", "cancelled": "cancel"}[state]))["result"]
    allowed = (state, operation) in {("running", "pause"), ("paused", "resume"), ("running", "end"),
                                    ("paused", "end"), ("running", "cancel"), ("paused", "cancel")}
    request = action(current, operation, 20)
    if not allowed:
        reject(db, request, "CONFLICT")
    else:
        result = submit(db, request)["result"]
        assert result["workflow_status"] == {"pause": "paused", "resume": "running", "end": "ended", "cancel": "cancelled"}[operation]
        assert result["closed_duration_microseconds"] == (1_200_000_000 if state == "running" else 600_000_000)
        assert result["has_open_interval"] == (operation == "resume")


def test_single_running_slot_start_resume_conflict_and_release(world):
    db = world[0]
    first = submit(db, start(world))["result"]
    for module in (world[2], world[3]):
        request = start(world, module_id=module)
        before = snapshot(db)
        with pytest.raises(ContractError, match=first["session_id"]) as exc:
            submit(db, request)
        assert exc.value.code == "CONFLICT" and snapshot(db) == before
    paused = submit(db, action(first, "pause"))["result"]
    second = submit(db, start(world, module_id=world[3]))["result"]
    reject(db, action(paused, "resume", 20), "CONFLICT")
    submit(db, action(second, "cancel", 20))
    resumed = submit(db, action(paused, "resume", 30))["result"]
    submit(db, action(resumed, "end", 40))
    assert submit(db, start(world))["result"]["workflow_status"] == "running"


@pytest.mark.parametrize("operation", ["pause", "end", "cancel"])
def test_zero_length_actions_and_adjacent_intervals(world, operation):
    db = world[0]
    first = submit(db, start(world))["result"]
    result = submit(db, action(first, operation, 0))["result"]
    assert result["closed_duration_microseconds"] == 0
    if operation == "pause":
        resumed = submit(db, action(result, "resume", 0))["result"]
        result = submit(db, action(resumed, "end", 0))["result"]
    retrospective_result = submit(db, retrospective(world, intervals=[interval(0, 0), interval(0, 10), interval(10, 10)]))["result"]
    assert retrospective_result["closed_duration_microseconds"] == 600_000_000


def test_cross_midnight_offsets_exact_microseconds_and_historical_overlap(world):
    db = world[0]
    live = submit(db, start(world))["result"]
    request = retrospective(world)
    request["payload"].update(intervals=[{"start_at": "2026-01-01T23:59:59.999999+08:00", "end_at": "2026-01-02T01:00:00.000001+09:00",
                                        "start_timezone": "literal-zone", "end_timezone": "other-label"}],
                              action_at="2026-01-02T00:00:00.000001+08:00")
    result = submit(db, request)["result"]
    assert result["closed_duration_microseconds"] == 2
    assert result["intervals"][0]["start"]["offset"] == "+08:00"
    assert result["intervals"][0]["end"]["offset"] == "+09:00"
    assert result["intervals"][0]["start"]["source_timezone"] == "literal-zone"
    again = submit(db, request | {"command_id": str(uuid4())})["result"]
    assert again["intervals"] == result["intervals"]
    assert next(r for r in records(db) if r["session_id"] == live["session_id"]) == live


def test_interval_and_action_validation_no_partial_writes(world):
    db = world[0]
    for items in ([], [interval(10, 0)], [interval(0, 20), interval(10, 30)], [interval(20, 30), interval(0, 10)],
                  [{"start_at": at()}], [{"start_at": at(), "end_at": None}],
                  [{"start_at": "2026-01-01T00:00:00", "end_at": at(10)}],
                  [{**interval(), "extra": 1}], [{**interval(), "start_timezone": " "}]):
        request = retrospective(world)
        request["payload"]["intervals"] = items
        reject(db, request)
    request = retrospective(world)
    request["payload"]["action_at"] = at(25)
    reject(db, request, "VALIDATION_ERROR")
    first = submit(db, start(world))["result"]
    reject(db, action(first, "pause", action_at="2026-01-01T01:59:59Z"), "VALIDATION_ERROR")
    paused = submit(db, action(first, "pause", 10))["result"]
    for operation in ("resume", "end", "cancel"):
        reject(db, action(paused, operation, 5), "VALIDATION_ERROR")
    for bad in ({"action_at": None}, {"action_at": "2026-01-01T00:00:00"}, {"action_at": 1}, {"extra": 1},
                {"source_timezone": " "}, {"expected_revision": True}, {"expected_revision": 1.0}):
        reject(db, action(paused, "end", **bad))


@pytest.mark.parametrize("value", ["1700000000", "-10", "0001-01-01T00:00:00+08:00", "9999-12-31T23:59:59-08:00",
                                  "2026-01-01T10:00:00+08:00:01", "2026-01-01T10:00:00-08:00:00.001"])
def test_times_require_iso_calendar_offset_and_representable_utc(world, value):
    reject(world[0], start(world, action_at=value))
    reject(world[0], retrospective(world, intervals=[{"start_at": value, "end_at": at(10)}]))


def test_strict_full_payloads_provenance_and_missing_references(world):
    db = world[0]
    first = submit(db, start(world))["result"]
    ended = submit(db, action(first, "end", 40))["result"]
    result = submit(db, outcome(world))["result"]
    requests = [start(world), action(ended, "end"), metadata(ended), time_correction(ended), outcome(world), outcome_correction(result)]
    for request in requests:
        for field, value in request["payload"].items():
            # These helpers supply required fields; optional nullable/defaulted fields are separately checked below.
            if field in {"task_id", "planned_duration_minutes"} and request["command_type"] == "session.start":
                continue
            invalid = copy.deepcopy(request)
            invalid["payload"][field] = []
            reject(db, invalid)
        invalid = copy.deepcopy(request)
        invalid["payload"]["extra"] = 1
        reject(db, invalid)
        for field in ("actor", "client_id", "source_ref"):
            invalid = copy.deepcopy(request)
            invalid["provenance"][field] = " "
            reject(db, invalid)
    for request in (metadata(ended), time_correction(ended), outcome_correction(result)):
        for field in request["payload"]:
            invalid = copy.deepcopy(request)
            del invalid["payload"][field]
            reject(db, invalid)
        for source in (None, " "):
            invalid = copy.deepcopy(request)
            invalid["provenance"]["source_ref"] = source
            reject(db, invalid, "VALIDATION_ERROR")
        invalid = copy.deepcopy(request)
        invalid["payload"]["expected_revision"] = 99
        reject(db, invalid, "CONFLICT")
    for changes in ({"title": None}, {"title": " "}, {"title": "a" * 121}, {"planned_duration_minutes": 0},
                    {"planned_duration_minutes": True}, {"planned_duration_minutes": 2.5}, {"task_id": "bad"},
                    {"completion_status": "complete"}, {"workflow_status": "running"}):
        reject(db, start(world, **changes))
    for request in (metadata(ended, task_id=str(uuid4())), outcome(world, task_id=str(uuid4()), task_revision=1)):
        reject(db, request, "NOT_FOUND")
    reject(db, action(ended, "end", session_id=str(uuid4())), "NOT_FOUND")
    reject(db, outcome_correction(result, outcome_id=str(uuid4())), "NOT_FOUND")


def test_explicit_terminal_time_correction_and_evidence_history(world):
    db = world[0]
    live = submit(db, start(world))["result"]
    reject(db, time_correction(live, intervals=[interval()]), "CONFLICT")
    paused = submit(db, action(live, "pause"))["result"]
    reject(db, time_correction(paused), "CONFLICT")
    reject(db, action(paused, "end", 40, evidence_status="verified", verification=verification(3)), "VALIDATION_ERROR")
    ended = submit(db, action(paused, "end", 40))["result"]
    verified = submit(db, metadata(ended, evidence_status="verified", verification=verification(4)))["result"]
    reject(db, metadata(verified, title="changed", evidence_status="verified", verification=verification(5)), "VALIDATION_ERROR")
    reject(db, time_correction(verified, intervals=[interval(0, 20)], evidence_status="verified", verification=verification(5)), "VALIDATION_ERROR")
    corrected = submit(db, time_correction(verified, intervals=[interval(0, 20)]))["result"]
    assert corrected["closed_duration_microseconds"] == 1_200_000_000
    assert corrected["workflow_status"] == "ended" and corrected["title"] == verified["title"]
    reverification = submit(db, time_correction(corrected, evidence_status="verified", verification=verification(6)))["result"]
    assert reverification["verification"]["content_revision"] == 6
    assert records(db, history=True)[3] == verified
    # Time correction cannot implicitly reopen or alter metadata.
    reject(db, time_correction(reverification, workflow_status="running"))
    reject(db, metadata(reverification, intervals=[interval()]))
    reject(db, time_correction(reverification, evidence_status="verified", verification=verification(1)))
    assert submit(db, start(world))["result"]["workflow_status"] == "running"


@pytest.mark.parametrize("state", ["ended", "cancelled"])
def test_retrospective_terminal_states_and_cancel_preserves_effort(world, state):
    request = retrospective(world)
    request["payload"]["workflow_status"] = state
    result = submit(world[0], request)["result"]
    assert result["workflow_status"] == state and result["closed_duration_microseconds"] == 1_200_000_000
    assert "completion_status" not in result and not result["has_open_interval"]
    for bad in ("running", "paused", "done", None):
        invalid = copy.deepcopy(request)
        invalid["command_id"] = str(uuid4())
        invalid["payload"]["workflow_status"] = bad
        reject(world[0], invalid)


@pytest.mark.parametrize("completion", ["unknown", "complete", "incomplete"])
def test_independent_outcome_feedback_and_revision_links(world, completion):
    db = world[0]
    task, milestone = linked_world(world)
    session = submit(db, start(world, task_id=task["task_id"]))["result"]
    original = submit(db, outcome(world))["result"]
    assert original["completion_status"] == "unknown"
    linked = submit(db, outcome_correction(original, **links(task, session, milestone), completion_status=completion,
                                          evidence_status="confirmed", confirmation=confirmation()))["result"]
    assert linked["completion_status"] == completion
    done_task = submit(db, update(task, workflow_status="done", completion_status="complete"))["result"]
    ended = submit(db, action(session, "end"))["result"]
    assert linked["task_revision"] == linked["session_revision"] == 1
    assert records(db, "outcome") == [linked]
    assert service.list_intentions(db, "milestone")["result"] == [milestone]
    # Explicit all-null replacement clears links; old revision/context remains.
    cleared = submit(db, outcome_correction(linked, task_id=None, task_revision=None, session_id=None, session_revision=None,
                                           milestone_id=None, milestone_revision=None))["result"]
    assert records(db, "outcome", history=True) == [original, linked, cleared]
    assert service.list_intentions(db, "task")["result"] == [done_task]
    assert records(db) == [ended]


@pytest.mark.parametrize("kind", ["task", "session", "milestone"])
def test_paired_existing_same_module_pinned_associations(world, kind):
    db = world[0]
    task, milestone = linked_world(world)
    session = submit(db, retrospective(world))["result"]
    targets = {"task": task, "session": session, "milestone": milestone}
    own = targets[kind]
    valid = {kind + "_id": own[kind + "_id"], kind + "_revision": 1}
    submit(db, outcome(world, **valid))
    for changes in ({kind + "_id": own[kind + "_id"]}, {kind + "_revision": 1},
                    {**valid, kind + "_revision": True}, {**valid, kind + "_revision": 0}, {**valid, kind + "_revision": 1.0},
                    {**valid, kind + "_id": "malformed"}):
        reject(db, outcome(world, **changes))
    reject(db, outcome(world, **{**valid, kind + "_revision": 99}), "NOT_FOUND")
    reject(db, outcome(world, **{**valid, kind + "_id": str(uuid4())}), "NOT_FOUND")
    reject(db, outcome(world, module_id=world[3], **valid), "CONFLICT")
    if kind == "task":
        reject(db, start(world, module_id=world[3], task_id=task["task_id"]), "CONFLICT")


@pytest.mark.parametrize("workflow", ["todo", "in_progress", "done", "cancelled"])
def test_links_accept_all_intention_workflows(world, workflow):
    db = world[0]
    feedback = "complete" if workflow == "done" else "unknown"
    task = submit(db, create(world, workflow_status=workflow, completion_status=feedback))["result"]
    milestone = submit(db, create(world, "milestone", workflow_status=workflow, completion_status=feedback))["result"]
    session = submit(db, start(world, task_id=task["task_id"]))["result"]
    submit(db, outcome(world, **links(task, session, milestone)))
    assert service.list_intentions(db, "milestone")["result"] == [milestone]


def test_outcome_correction_verified_changed_content_and_strict_feedback(world):
    db = world[0]
    original = submit(db, outcome(world, evidence_status="verified", verification=verification(1)))["result"]
    for changes in ({"statement": "changed"}, {"completion_status": "incomplete"}):
        reject(db, outcome_correction(original, **changes, evidence_status="verified", verification=verification(2)), "VALIDATION_ERROR")
    unknown = submit(db, outcome_correction(original, statement="explicit correction"))["result"]
    verified = submit(db, outcome_correction(unknown, evidence_status="verified", verification=verification(3)))["result"]
    assert records(db, "outcome", history=True) == [original, unknown, verified]
    for changes in ({"completion_status": None}, {"completion_status": "failed"}, {"statement": " "},
                    {"workflow_status": "done"}, {"evidence_status": "confirmed"}, {"evidence_status": "verified"},
                    {"confirmation": confirmation()}, {"verification": verification(1)}, {"evidence_status": "unverified"}):
        reject(db, outcome(world, **changes))
    unverified = outcome(world, evidence_status="unverified")
    unverified["provenance"]["source_ref"] = "synthetic:source"
    submit(db, unverified)


@pytest.mark.parametrize("ancestor", [False, True])
@pytest.mark.parametrize("lifecycle", ["disable", "archive"])
@pytest.mark.parametrize("initial_state", ["running", "paused"])
@pytest.mark.parametrize("operation", ["pause", "end", "cancel"])
def test_inactive_cleanup_release_and_no_implicit_changes(world, ancestor, lifecycle, initial_state, operation):
    db = world[0]
    request = start(world)
    response = submit(db, request)
    current = response["result"]
    if initial_state == "paused":
        current = submit(db, action(current, "pause"))["result"]
    result = submit(db, outcome(world))["result"]
    target = world[1] if ancestor else world[2]
    mutate(db, lifecycle, module_id=target)
    assert records(db) == [current]  # lifecycle never edits sessions
    assert submit(db, request) == response
    for blocked in (start(world), retrospective(world), outcome(world), metadata(current), outcome_correction(result)):
        reject(db, blocked, "CONFLICT")
    if initial_state == "paused":
        reject(db, action(current, "resume", 20), "CONFLICT")
    if operation == "pause" and initial_state == "paused":
        reject(db, action(current, operation, 20), "CONFLICT")
        return
    closed = submit(db, action(current, operation, 20))["result"]
    assert not closed["has_open_interval"]
    if closed["workflow_status"] in ("ended", "cancelled"):
        reject(db, time_correction(closed), "CONFLICT")
    other = submit(db, start(world, module_id=world[3]))["result"]
    submit(db, action(other, "end", 20))
    mutate(db, "enable" if lifecycle == "disable" else "restore", module_id=target)
    if closed["workflow_status"] == "paused":
        assert submit(db, action(closed, "resume", 30))["result"]["has_open_interval"]
    else:
        submit(db, time_correction(closed, action_at=at(40)))
    submit(db, outcome_correction(result, completion_status="incomplete"))


def request_for_operation(world, operation):
    db = world[0]
    task, milestone = linked_world(world)
    if operation == "start":
        return start(world, task_id=task["task_id"])
    if operation == "record":
        return retrospective(world, task_id=task["task_id"])
    session = submit(db, start(world, task_id=task["task_id"]))["result"]
    if operation == "resume":
        session = submit(db, action(session, "pause"))["result"]
    if operation == "correct":
        session = submit(db, action(session, "end", 40))["result"]
        return time_correction(session, intervals=[interval(0, 5), interval(20, 30)])
    if operation == "update":
        return metadata(session, title="synthetic changed")
    if operation in ("outcome.record", "outcome.correct"):
        request = outcome(world, **links(task, session, milestone))
        if operation == "outcome.correct":
            original = submit(db, request)["result"]
            request = outcome_correction(original, statement="synthetic changed")
        return request
    return action(session, operation, 30)


OPERATIONS = ["start", "pause", "resume", "end", "cancel", "record", "update", "correct", "outcome.record", "outcome.correct"]


@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_command_original_receipt_and_conflict_after_archive_restart(world, operation):
    db = world[0]
    request = request_for_operation(world, operation)
    response = submit(db, request)
    mutate(db, "archive", module_id=world[1])
    storage.initialize(db)
    before = snapshot(db)
    assert submit(db, request) == response
    changed = copy.deepcopy(request)
    changed["issued_at"] = "2026-01-02T00:00:00Z"
    reject(db, changed, "CONFLICT")
    assert snapshot(db) == before


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("failure", ["business", "receipt", "child"])
def test_every_command_business_interval_link_receipt_failure_atomic(world, operation, failure):
    db = world[0]
    request = request_for_operation(world, operation)
    is_outcome = operation.startswith("outcome.")
    target = "receipts" if failure == "receipt" else (("outcome_links" if is_outcome else "session_intervals") if failure == "child"
                                                       else ("outcome_revisions" if is_outcome else "session_revisions"))
    with sqlite3.connect(db) as conn:
        conn.execute(f"CREATE TRIGGER fail_synthetic BEFORE INSERT ON {target} BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
    before = snapshot(db)
    with pytest.raises(sqlite3.IntegrityError):
        submit(db, request)
    assert snapshot(db) == before
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TRIGGER fail_synthetic")
    response = submit(db, request)
    assert submit(db, request) == response


@pytest.mark.parametrize("operation", ["record", "correct"])
def test_partial_interval_insert_failure_and_identity_failure(world, operation):
    db = world[0]
    request = request_for_operation(world, operation)
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TRIGGER fail_synthetic BEFORE INSERT ON session_intervals WHEN NEW.position = 1 BEGIN SELECT RAISE(ABORT, 'second interval'); END")
    before = snapshot(db)
    with pytest.raises(sqlite3.IntegrityError):
        submit(db, request)
    assert snapshot(db) == before
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TRIGGER fail_synthetic")
        conn.execute("CREATE TRIGGER fail_identity BEFORE INSERT ON sessions BEGIN SELECT RAISE(ABORT, 'identity'); END")
    with pytest.raises(sqlite3.IntegrityError):
        submit(db, retrospective(world))
    assert snapshot(db) == before


@pytest.mark.parametrize("kind", ["session", "outcome"])
def test_query_filters_deterministic_history_and_no_writes(world, kind, monkeypatch):
    db = world[0]
    make = retrospective if kind == "session" else outcome
    first = submit(db, make(world))["result"]
    second = submit(db, make(world))["result"]
    revised = submit(db, metadata(first) if kind == "session" else outcome_correction(first))["result"]
    before = snapshot(db)
    monkeypatch.setattr(service, "now", lambda: (_ for _ in ()).throw(AssertionError("query clock")))
    assert records(db, kind) == sorted([second, revised], key=lambda r: r[kind + "_id"])
    assert records(db, kind, module_id=world[2], record_id=first[kind + "_id"], history=True) == [first, revised]
    assert records(db, kind, module_id=world[3]) == []
    assert records(db, kind, module_id=world[3], record_id=first[kind + "_id"]) == []
    for filters in ({"record_id": str(uuid4())}, {"module_id": str(uuid4())}):
        with pytest.raises(ContractError) as exc:
            records(db, kind, **filters)
        assert exc.value.code == "NOT_FOUND"
    assert snapshot(db) == before


def test_sql_running_predecessor_links_and_interval_foreign_keys(world):
    db = world[0]
    task, milestone = linked_world(world)
    first = submit(db, start(world))["result"]
    result = submit(db, outcome(world, **links(task, first, milestone)))["result"]
    revised = submit(db, outcome_correction(result))["result"]
    with storage.connect(db) as conn:
        for sql, args in [
            ("INSERT INTO sessions VALUES (?, ?, 'running')", (str(uuid4()), world[3])),
            ("UPDATE outcome_revisions SET previous_revision = NULL WHERE revision = 2", ()),
            ("UPDATE outcome_links SET module_id = ?", (world[3],)),
            ("UPDATE outcome_links SET task_revision = NULL", ()),
            ("INSERT INTO session_intervals VALUES (?, 99, 0, 'x', NULL, '{}')", (first["session_id"],)),
            ("UPDATE session_revisions SET task_id = ?", (str(uuid4()),)),
        ]:
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(sql, args)
    assert records(db, "outcome") == [revised]


def frozen_m4(db):
    """Pre-M5 schema 4 dump/requests; never generated by current initialization/models."""
    fixtures = Path(__file__).parent / "fixtures"
    commands = json.loads((fixtures / "m4.commands.synthetic.json").read_text(encoding="utf-8"))
    conn = sqlite3.connect(db)
    try:
        conn.executescript((fixtures / "m4.synthetic.sql").read_text(encoding="utf-8"))
        responses = {r[0]: json.loads(r[1]) for r in conn.execute("SELECT command_id, response FROM receipts")}
    finally:
        conn.close()
    assert len({r["command_type"] for r in commands["requests"]}) == 16
    return [(request, responses[request["command_id"]]) for request in commands["requests"]], commands["module_id"]


def old_fixture(db, version):
    if version == 1:
        request, response, rows, _ = m1_fixture(db)
        return [(request, response)], rows[0][0]
    if version == 2:
        request, response, module, _ = frozen_m2(db)
        return [(request, response)], module
    return {3: frozen_m3, 4: frozen_m4}[version](db)


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_populated_old_migrations_preserve_all_rows_and_original_receipts(tmp_path, version):
    db = tmp_path / "old.synthetic.sqlite3"
    pairs, module = old_fixture(db, version)
    before = snapshot(db)
    for call in (lambda: records(db), lambda: records(db, "outcome"), lambda: submit(db, pairs[0][0])):
        with pytest.raises(ContractError, match="db init"):
            call()
    assert snapshot(db) == before
    storage.initialize(db)
    storage.initialize(db)
    after = snapshot(db)
    assert all(after[table] == rows for table, rows in before.items())
    with storage.connect(db) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    for request, response in pairs:
        assert submit(db, request) == response
    if version == 4:
        mutate(db, "restore", module_id=module)
        assert len(service.list_intentions(db, "task", history=True)["result"]) == 5
        assert len(service.list_intentions(db, "milestone", history=True)["result"]) == 2
    world = db, None, module, None
    session = submit(db, retrospective(world))["result"]
    result = submit(db, outcome(world, session_id=session["session_id"], session_revision=1))["result"]
    populated = snapshot(db)
    storage.initialize(db)
    assert snapshot(db) == populated and records(db) == [session] and records(db, "outcome") == [result]
    for request, response in pairs:
        assert submit(db, request) == response


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_schema5_migration_failure_rolls_back_schema_data_and_version(tmp_path, monkeypatch, version):
    db = tmp_path / "old.synthetic.sqlite3"
    old_fixture(db, version)
    conn = sqlite3.connect(db)
    before = list(conn.iterdump())
    conn.close()
    connect = storage.connect

    def fail(*args, **kwargs):
        conn = connect(*args, **kwargs)
        conn.set_authorizer(lambda action, name, *_: sqlite3.SQLITE_DENY
                            if action == sqlite3.SQLITE_CREATE_TABLE and name == "outcome_links" else sqlite3.SQLITE_OK)
        return conn

    monkeypatch.setattr(storage, "connect", fail)
    with pytest.raises(sqlite3.DatabaseError):
        storage.initialize(db)
    conn = sqlite3.connect(db)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == version
    assert list(conn.iterdump()) == before
    conn.close()
    monkeypatch.setattr(storage, "connect", connect)
    storage.initialize(db)


def test_cli_fresh_processes_both_entry_points_cleanup_retry_and_errors(tmp_path):
    # Test-only startup injection also fixes the clock in the installed launcher;
    # production has no environment-controlled clock or additional write entry.
    clock_dir = tmp_path / "synthetic-clock"
    clock_dir.mkdir()
    (clock_dir / "sitecustomize.py").write_text(
        "from life_os import service\nservice.now = lambda: '2026-11-17T00:00:00Z'\n", encoding="utf-8")
    env = dict(os.environ, LIFE_OS_DATA_DIR=str(tmp_path / "synthetic-store"), PYTHONIOENCODING="utf-8",
               PYTHONPATH=str(clock_dir) + os.pathsep + os.environ.get("PYTHONPATH", ""))

    def run(*args, request=None, installed=False):
        entry = [str(Path(sys.executable).parent / "Scripts" / "life-os.exe")] if installed else [sys.executable, "-m", "life_os"]
        result = subprocess.run([*entry, "--json", *args], input=json.dumps(request) if request else None,
                                text=True, encoding="utf-8", env=env, capture_output=True)
        return result.returncode, json.loads(result.stdout), result.stderr

    assert run("session", "list")[0] == 3
    assert not (tmp_path / "synthetic-store").exists()
    assert run("db", "init")[0] == 0
    module = run("module", "create", "synthetic")[1]["result"]["id"]
    world = None, None, module, None
    request = start(world)
    response = run("submit", "-", request=request)[1]
    first = response["result"]
    assert response["recorded_at"] == first["recorded_at"] == "2026-11-17T00:00:00Z"
    paused = run("submit", "-", request=action(first, "pause"), installed=True)[1]["result"]
    assert paused["recorded_at"] == "2026-11-17T00:00:00Z"
    resumed = run("submit", "-", request=action(paused, "resume", 20))[1]["result"]
    assert run("db", "init")[0] == 0
    assert run("session", "list", "--session-id", first["session_id"], installed=True)[1]["result"] == [resumed]
    assert run("module", "archive", module)[0] == 0
    ended = run("submit", "-", request=action(resumed, "end", 30), installed=True)[1]["result"]
    assert ended["closed_duration_microseconds"] == 1_200_000_000
    assert run("submit", "-", request=request, installed=True)[1] == response
    assert run("session", "list", "--history")[1]["result"] == [first, paused, resumed, ended]
    assert run("submit", "-", request=outcome(world))[0] == 3
    assert run("module", "restore", module)[0] == 0
    result = run("submit", "-", request=outcome(world, session_id=ended["session_id"], session_revision=ended["revision"]))[1]["result"]
    assert run("outcome", "list", "--module-id", module, installed=True)[1]["result"] == [result]
    corrected = run("submit", "-", request=outcome_correction(result, completion_status="incomplete"), installed=True)[1]["result"]
    assert run("outcome", "list", "--outcome-id", result["outcome_id"], "--history")[1]["result"] == [result, corrected]
    assert run("session", "list", "--session-id", "bad")[0] == 2
    code, error, stderr = run("outcome", "list", "--outcome-id", str(uuid4()))
    assert code == 3 and error["error"]["code"] == "NOT_FOUND" and stderr == ""
    assert run("session", "start")[0] == 2 and run("outcome", "record")[0] == 2
