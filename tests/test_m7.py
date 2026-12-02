"""M7 golden acceptance; temporary synthetic stores and deterministic clocks only."""

import copy
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from life_os import analytics, exchange, service, storage
from life_os.contracts import ContractError
from test_m3 import (activity, confirmation, correct, definitions, envelope, metric,
                     mutate, submit, verification)
from test_m4 import create, update
from test_m5 import action, frozen_m4, snapshot

AS_OF = "2026-11-17T12:00:00+08:00"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    # Deliberately later than report end: user-selected current-record policy B.
    monkeypatch.setattr(service, "now", lambda: "2026-11-20T00:00:00Z")


@pytest.fixture
def world(tmp_path):
    db = tmp_path / "m7.synthetic.sqlite3"
    storage.initialize(db)
    parent = mutate(db, "create", name="synthetic parent", parent_id=None)["id"]
    module = mutate(db, "create", name="合成子模块", parent_id=parent)["id"]
    config = definitions()
    config["metrics"][0]["aggregation"] = "sum"
    mutate(db, "configure", module_id=module, config=config)
    return db, parent, module, config


def report(world, **kwargs):
    return analytics.report(world[0], **{"as_of": AS_OF, **kwargs})["result"]


def record_session(world, intervals, *, state="ended", **changes):
    return submit(world[0], envelope("session.record", {
        "module_id": world[2], "title": "合成会话", "action_at": "2026-11-21T00:00:00Z",
        "workflow_status": state, "intervals": [{"start_at": a, "end_at": b} for a, b in intervals],
        "evidence_status": "unknown", **changes}))["result"]


def start_session(world, at, **changes):
    return submit(world[0], envelope("session.start", {"module_id": world[2], "title": "合成 running",
                    "action_at": at, "evidence_status": "unknown", **changes}))["result"]


def cli(world, *args, json_mode=True, extra_env=None):
    env = {**os.environ, "LIFE_OS_DATA_DIR": str(world[0].parent), "PYTHONIOENCODING": "utf-8",
           "LIFE_OS_TIMEZONE": "Asia/Shanghai", **(extra_env or {})}
    # CLI expects the fixed filename; all copying is inside the temporary fixture.
    cli_db = world[0].parent / "life-os.sqlite3"
    cli_db.write_bytes(world[0].read_bytes())
    return subprocess.run([sys.executable, "-m", "life_os", *(["--json"] if json_mode else []), *args],
                          capture_output=True, text=True, encoding="utf-8", env=env, timeout=20)


@pytest.fixture
def golden(world):
    db = world[0]
    # Shanghai 7-day: [Nov11 00:00, Nov17 12:00); 30-day: [Oct19 00:00, Nov17 12:00).
    for when in ("2026-10-18T23:59:59.999999+08:00", "2026-10-19T00:00:00+08:00",
                 "2026-11-10T23:59:59.999999+08:00", "2026-11-11T00:00:00+08:00",
                 "2026-11-16T16:00:00Z", "2026-11-17T12:00:00+08:00", None):
        submit(db, activity(world, occurred_at=when))
    for when, value in (("2026-10-19T00:00:00+08:00", 7), ("2026-11-11T00:00:00+08:00", 2),
                        ("2026-11-16T23:00:00+08:00", 3), ("2026-11-17T12:00:00+08:00", 9)):
        submit(db, metric(world, occurred_at=when, value=value))
    submit(db, metric(world, value=0, evidence_status="confirmed", confirmation=confirmation()))  # time unknown
    # Closed: 30min clipping + 120min cross-midnight with a 60min pause + cancelled 15min + overlapping 30min.
    record_session(world, [("2026-11-10T23:30:00+08:00", "2026-11-11T00:30:00+08:00")])
    record_session(world, [("2026-11-16T23:30:00+08:00", "2026-11-17T00:30:00+08:00"),
                           ("2026-11-17T01:30:00+08:00", "2026-11-17T02:30:00+08:00")])
    record_session(world, [("2026-11-17T02:00:00+08:00", "2026-11-17T02:15:00+08:00")], state="cancelled")
    record_session(world, [("2026-11-17T02:00:00+08:00", "2026-11-17T02:30:00+08:00")])
    record_session(world, [("2026-10-19T00:00:00+08:00", "2026-10-19T01:00:00+08:00")])
    start_session(world, "2026-11-17T11:00:00+08:00")
    due = "2026-11-16T00:00:00+08:00"
    for workflow, completion in (("done", "complete"), ("todo", "unknown"), ("in_progress", "incomplete"),
                                 ("cancelled", "unknown"), ("cancelled", "incomplete")):
        submit(db, create(world, due_at=due, workflow_status=workflow, completion_status=completion))
    submit(db, create(world))
    submit(db, create(world, due_at="2026-11-17T12:00:00+08:00"))
    submit(db, create(world, due_at="2026-10-19T00:00:00+08:00", workflow_status="done", completion_status="complete"))
    return world


@pytest.mark.parametrize("days,activities,metric_sum,minutes,due,numerator,denominator", [
    (7, 2, 5, 195, 5, 1, 3), (30, 4, 12, 285, 6, 2, 4)])
def test_hand_computed_golden_service_and_cli(golden, days, activities, metric_sum, minutes, due, numerator, denominator):
    result = report(golden, days=days)
    totals = result["totals"]
    assert totals["activities"]["record_count"] == activities
    assert totals["activities"]["coverage"]["exclusions"]["unknown_time"] == 1
    assert totals["metrics"]["groups"][0]["aggregate"] == {"status": "data", "value": metric_sum}
    assert totals["sessions"]["closed_microseconds"] == minutes * 60_000_000
    assert totals["sessions"]["provisional_microseconds"] == 60 * 60_000_000
    assert totals["sessions"]["closed_minutes"] == f"{minutes}.00"
    assert totals["sessions"]["workflow_counts"]["cancelled"] == 1
    task = totals["tasks"]
    assert (task["due_tasks"], task["numerator"], task["denominator"]) == (due, numerator, denominator)
    assert task["completion_rate"] == numerator / denominator
    assert task["workflow_counts"]["cancelled"] == 2
    assert task["completion_counts"]["unknown"] == 2
    assert task["completion_counts"]["incomplete"] == 2
    assert task["noncancelled_completion_counts"]["unknown"] == 1
    assert task["coverage"]["exclusions"]["no_due_at"] == 1
    assert result["selection"] == {"revision_policy": "current_latest", "recorded_at_cutoff": False,
                                    "historical_snapshot": False, "evidence": list(analytics.EVIDENCE)}
    assert result["window"]["today_incomplete"] and len(result["window"]["dates"]) == days
    assert result["window"]["dates"][-1]["incomplete"]
    daily = {r["date"]: r for r in totals["sessions"]["daily"]}
    assert daily["2026-11-16"]["closed_minutes"] == "30.00"
    assert daily["2026-11-17"]["closed_minutes"] == "135.00"
    assert sum(r["closed_microseconds"] for r in daily.values()) == totals["sessions"]["closed_microseconds"]
    output = cli(golden, "analytics", "report", "--days", str(days), "--as-of", AS_OF, "--timezone", "Asia/Shanghai")
    assert output.returncode == 0, output.stderr
    assert json.loads(output.stdout)["result"] == result


def test_empty_unknown_and_no_inferred_confirmed_zero(world):
    result = report(world)
    totals = result["totals"]
    assert totals["activities"]["record_count"] == 0
    assert totals["metrics"]["status"] == totals["sessions"]["status"] == "no_data"
    assert totals["tasks"]["completion_rate"] is None
    assert totals["tasks"]["rate_status"] == "not_applicable"
    assert all(s["zero_coverage_status"] == "unknown" for s in totals.values())
    record_session(world, [("2026-11-17T00:00:00+08:00", "2026-11-17T00:00:00+08:00")],
                   evidence_status="confirmed", confirmation=confirmation())
    zero = submit(world[0], metric(world, value=0, occurred_at="2026-11-17T00:00:00+08:00",
                                evidence_status="confirmed", confirmation=confirmation()))["result"]
    totals = report(world)["totals"]
    assert totals["sessions"]["record_count"] == 1 and totals["sessions"]["closed_microseconds"] == 0
    assert totals["sessions"]["status"] == "data" and totals["sessions"]["zero_coverage_status"] == "unknown"
    group = totals["metrics"]["groups"][0]
    assert group["aggregate"]["value"] == 0 and group["confirmed_zero_observations"] == 1
    assert group["zero_coverage_status"] == "unknown"
    submit(world[0], correct(zero, "metric", evidence_status="verified", verification=verification(2)))
    group = report(world)["totals"]["metrics"]["groups"][0]
    assert group["verified_zero_observations"] == 1
    filtered = report(world, evidence=["unknown"])["totals"]
    assert filtered["metrics"]["groups"][0]["aggregate"] == {"status": "no_data", "value": None}
    assert filtered["sessions"]["zero_coverage_status"] == "unknown"


def test_latest_correction_before_filter_and_no_recording_time_cutoff(world):
    db = world[0]
    original = submit(db, activity(world, occurred_at="2026-11-11T00:00:00+08:00",
                                  evidence_status="confirmed", confirmation=confirmation()))["result"]
    updated = submit(db, correct(original, "activity", occurred_at="2026-11-17T12:00:00+08:00",
                                 evidence_status="unknown", confirmation=None))["result"]
    result = report(world, evidence=["confirmed"])["totals"]["activities"]
    assert result["record_count"] == 0 and result["coverage"]["superseded_revisions"] == 1
    assert result["coverage"]["exclusions"]["evidence"] == 1
    submit(db, correct(updated, "activity", occurred_at="2026-11-16T00:00:00+08:00"))
    assert report(world)["totals"]["activities"]["record_count"] == 1
    task = submit(db, create(world, due_at="2026-11-16T00:00:00+08:00"))["result"]
    submit(db, update(task, workflow_status="done", completion_status="complete"))
    assert report(world)["totals"]["tasks"]["numerator"] == 1
    # Unknown occurrence cannot borrow a recording timestamp inside the window.
    submit(db, activity(world))
    assert report(world)["totals"]["activities"]["coverage"]["exclusions"]["unknown_time"] == 1


def test_current_tree_scope_inactive_and_evidence_union(world):
    db, parent, module, config = world
    other = mutate(db, "create", name="synthetic other", parent_id=None)["id"]
    grandchild = mutate(db, "create", name="synthetic grandchild", parent_id=module)["id"]
    mutate(db, "configure", module_id=grandchild, config=config)
    for mid, evidence in ((module, "unknown"), (grandchild, "confirmed")):
        request = activity((db, parent, mid, config), occurred_at="2026-11-16T00:00:00Z", evidence_status=evidence)
        if evidence == "confirmed":
            request["payload"]["confirmation"] = confirmation()
        submit(db, request)
    assert report(world, module_id=parent)["totals"]["activities"]["record_count"] == 0
    assert report(world, module_id=parent, subtree=True)["totals"]["activities"]["record_count"] == 2
    mutate(db, "move", module_id=module, parent_id=other)
    assert report(world, module_id=parent, subtree=True)["outside_scope"]["activities"] == 2
    mutate(db, "disable", module_id=grandchild)
    mutate(db, "archive", module_id=other)
    result = report(world, module_id=other, subtree=True, evidence=["unknown", "confirmed"])
    assert result["scope"]["hierarchy"] == "current" and result["scope"]["include_inactive"]
    assert result["totals"]["activities"]["record_count"] == 2
    assert all(m["effective_state"] == "archived" for m in result["modules"])
    assert report(world, evidence=["confirmed"])["totals"]["activities"]["record_count"] == 1


@pytest.mark.parametrize("operation,expected", [("sum", 6), ("mean", 2), ("min", 1), ("max", 3),
                                              ("count", 3), ("last", 3), ("none", None)])
def test_metric_aggregations_and_revision_deduplication(world, operation, expected):
    db, parent, module, config = world
    changed_config = copy.deepcopy(config)
    changed_config["metrics"][0]["aggregation"] = operation
    mutate(db, "configure", module_id=module, config=changed_config)
    for day, value in ((11, 1), (12, 2), (13, 3)):
        observation = submit(db, metric(world, definition_revision=2, value=value,
                          occurred_at=f"2026-11-{day}T00:00:00+08:00"))["result"]
    submit(db, correct(observation, "metric", evidence_status="confirmed", confirmation=confirmation()))
    group = report(world)["totals"]["metrics"]["groups"][0]
    assert group["aggregate"]["value"] == expected
    assert group["aggregate"]["status"] == ("not_aggregated" if operation == "none" else "data")
    assert group["coverage"]["included_records"] == 3 and group["coverage"]["superseded_revisions"] == 1


def test_metric_units_definitions_modules_and_identical_revisions_are_separate(world):
    db, parent, module, config = world
    for revision, unit in ((1, "items"), (2, "items"), (3, "seconds")):
        if revision > 1:
            config = copy.deepcopy(config)
            config["metrics"][0]["unit"] = unit
            mutate(db, "configure", module_id=module, config=config)
        submit(db, metric((db, parent, module, config), definition_revision=revision, value=revision,
                          occurred_at="2026-11-16T00:00:00Z"))
    other = mutate(db, "create", name="synthetic other", parent_id=parent)["id"]
    mutate(db, "configure", module_id=other, config=config)
    submit(db, metric((db, parent, other, config), value=4, occurred_at="2026-11-16T00:00:00Z"))
    # Distinct definition in original module; boolean false is a value, never numeric Confirmed Zero.
    submit(db, metric(world, index=2, value=False, occurred_at="2026-11-16T00:00:00Z"))
    groups = report(world)["totals"]["metrics"]["groups"]
    assert len(groups) == 5
    assert sorted(g["aggregate"]["value"] for g in groups if g["value_type"] == "number") == [1, 2, 3, 4]
    assert next(g for g in groups if g["value_type"] == "boolean")["aggregate"]["value"] is False
    assert all(g["confirmed_zero_observations"] == 0 for g in groups)


@pytest.mark.parametrize("workflow,feedback", [("todo", "unknown"), ("todo", "incomplete"),
    ("in_progress", "unknown"), ("in_progress", "incomplete"), ("done", "complete"),
    ("cancelled", "unknown"), ("cancelled", "incomplete")])
def test_all_legal_task_pairs_and_zero_denominator(world, workflow, feedback):
    submit(world[0], create(world, due_at="2026-11-11T00:00:00+08:00", workflow_status=workflow,
                           completion_status=feedback, evidence_status="confirmed", confirmation=confirmation()))
    t = report(world)["totals"]["tasks"]
    assert t["denominator"] == (0 if workflow == "cancelled" else 1)
    assert t["numerator"] == int(workflow == "done")
    assert t["completion_counts"][feedback] == 1 and t["workflow_counts"][workflow] == 1
    assert t["completion_rate"] == (None if workflow == "cancelled" else int(workflow == "done"))
    assert t["zero_coverage_status"] == "unknown"


@pytest.mark.parametrize("as_of,zone,start", [
    (AS_OF, "Asia/Shanghai", "2026-11-10T16:00:00Z"),
    ("2026-11-17T04:00:00Z", "Asia/Shanghai", "2026-11-10T16:00:00Z"),
    ("2026-11-17T00:00:00+08:00", "Asia/Shanghai", "2026-11-10T16:00:00Z"),
    ("2026-11-17T01:00:00+14:00", "America/New_York", "2026-11-10T05:00:00Z")])
def test_window_midnight_offsets_and_report_zone(world, as_of, zone, start):
    window = report(world, as_of=as_of, timezone_name=zone)["window"]
    assert window["start_at"] == start
    assert window["end_at"] == analytics.stamp(datetime.fromisoformat(as_of))
    if as_of.endswith("T00:00:00+08:00"):
        assert window["dates"][-1]["start_at"] == window["dates"][-1]["end_at"]


@pytest.mark.parametrize("start,end,as_of,expected_hours", [
    ("2026-03-08T00:00:00-05:00", "2026-03-09T00:00:00-04:00", "2026-03-09T12:00:00-04:00", 23),
    ("2026-11-01T00:00:00-04:00", "2026-11-02T00:00:00-05:00", "2026-11-02T12:00:00-05:00", 25)])
def test_dst_real_elapsed_time(world, start, end, as_of, expected_hours):
    record_session(world, [(start, end)])
    result = report(world, as_of=as_of, timezone_name="America/New_York")
    s = result["totals"]["sessions"]
    assert s["closed_microseconds"] == expected_hours * 3_600_000_000
    assert next(day for day in s["daily"] if day["date"] == start[:10])["closed_microseconds"] == s["closed_microseconds"]


def test_pauses_closed_clipping_open_exact_microseconds_and_rounding(world):
    db = world[0]
    running = start_session(world, "2026-11-16T23:59:59.999999+08:00")
    paused = submit(db, action(running, "pause", action_at="2026-11-17T00:00:00.000001+08:00"))["result"]
    resumed = submit(db, action(paused, "resume", action_at="2026-11-17T11:59:59.699999+08:00"))["result"]
    before = snapshot(db)
    s = report(world)["totals"]["sessions"]
    assert s["closed_microseconds"] == 2 and s["provisional_microseconds"] == 300001
    assert s["closed_minutes"] == "0.00" and s["provisional_minutes"] == "0.01"
    days = {day["date"]: day for day in s["daily"]}
    assert days["2026-11-16"]["closed_microseconds"] == days["2026-11-17"]["closed_microseconds"] == 1
    assert snapshot(db) == before
    assert service.list_work_records(db, "session")["result"] == [resumed]
    # Terminal interval extending past as_of is clipped, regardless of later recorded_at/action.
    submit(db, action(resumed, "end", action_at="2026-11-17T12:01:00+08:00"))
    s = report(world)["totals"]["sessions"]
    assert s["closed_microseconds"] == 300003 and s["provisional_microseconds"] == 0


@pytest.mark.parametrize("left,right,included", [
    ("2026-11-10T23:00:00+08:00", "2026-11-11T00:00:00+08:00", False),
    ("2026-11-17T12:00:00+08:00", "2026-11-17T12:01:00+08:00", False),
    ("2026-11-11T00:00:00+08:00", "2026-11-11T00:00:00+08:00", True),
    ("2026-11-17T12:00:00+08:00", "2026-11-17T12:00:00+08:00", False)])
def test_session_boundary_and_zero_interval_records(world, left, right, included):
    record_session(world, [(left, right)])
    assert report(world)["totals"]["sessions"]["record_count"] == int(included)


@pytest.mark.parametrize("changes", [{"days": 1}, {"days": True}, {"days": "7"}, {"as_of": "2026-11-17"},
    {"as_of": "2026-11-17T12:00:00"}, {"as_of": "1234567890"}, {"as_of": "2026-11-17T12:00:00+08:00:30"},
    {"as_of": "0001-01-01T00:00:00Z"}, {"as_of": "9999-12-31T00:00:00Z"},
    {"evidence": []}, {"evidence": ["bad"]}, {"evidence": "confirmed"}, {"evidence": [None]},
    {"module_id": "invalid"}, {"subtree": True}, {"subtree": 1}, {"timezone_name": None}])
def test_invalid_service_parameters_are_clear_and_readonly(world, changes):
    before = snapshot(world[0])
    with pytest.raises(ContractError) as exc:
        report(world, **changes)
    assert exc.value.code == "VALIDATION_ERROR" and exc.value.message
    assert snapshot(world[0]) == before


def test_missing_module(world):
    with pytest.raises(ContractError, match="Module") as exc:
        report(world, module_id=str(uuid4()))
    assert exc.value.code == "NOT_FOUND"


@pytest.mark.parametrize("args", [("--days", "8"), ("--as-of", "invalid"), ("--module-id", "bad"),
                                  ("--evidence", "bad"), ("--subtree",)])
def test_cli_parameter_errors(world, args):
    output = cli(world, "analytics", "report", *args)
    assert output.returncode == 2
    error = json.loads(output.stdout)["error"]
    assert error["code"] == "VALIDATION_ERROR" and not error["retryable"]


def test_timezone_fallback_visible_machine_conversion_and_environment(world, monkeypatch):
    result = report(world, timezone_name="Invalid/Zone")
    assert result["window"]["timezone_source"] == "machine"
    assert result["window"]["as_of_local"] == datetime.fromisoformat(AS_OF).astimezone().isoformat()
    assert result["warnings"][0]["code"] == "TIMEZONE_FALLBACK"
    assert "确认" in result["warnings"][0]["message"] and "--timezone" in result["warnings"][0]["message"]
    first = datetime.fromisoformat(AS_OF).astimezone().date()
    from datetime import timedelta
    expected = datetime.combine(first - timedelta(days=6), datetime.min.time()).astimezone(timezone.utc)
    assert result["window"]["start_at"] == analytics.stamp(expected)
    def unavailable(name):
        raise analytics.ZoneInfoNotFoundError(name)
    monkeypatch.setattr(analytics, "ZoneInfo", unavailable)
    assert report(world)["window"]["timezone_source"] == "machine"
    output = cli(world, "analytics", "report", "--as-of", AS_OF, extra_env={"LIFE_OS_TIMEZONE": "Invalid/Zone"})
    assert json.loads(output.stdout)["result"]["warnings"][0]["code"] == "TIMEZONE_FALLBACK"


def test_query_readonly_no_receipt_no_clock_when_fixed_and_old_store_no_migration(world, monkeypatch, tmp_path):
    db = world[0]
    before = snapshot(db)
    before_bytes = db.read_bytes()
    monkeypatch.setattr(service, "now", lambda: (_ for _ in ()).throw(AssertionError("fixed as_of must not read clock")))
    connections = []
    real_connect = analytics.connect
    def observe(path, **kwargs):
        assert kwargs == {"readonly": True}
        conn = real_connect(path, **kwargs)
        events = []
        conn.set_trace_callback(events.append)
        connections.append(events)
        return conn
    monkeypatch.setattr(analytics, "connect", observe)
    assert report(world) == report(world)
    assert len(connections) == 2 and all("BEGIN" in events for events in connections)
    assert all(all(sql.startswith(("SELECT", "PRAGMA", "BEGIN")) for sql in events) for events in connections)
    assert snapshot(db) == before and db.read_bytes() == before_bytes
    missing = tmp_path / "absent" / "life-os.sqlite3"
    with pytest.raises(ContractError) as exc:
        analytics.report(missing, as_of=AS_OF)
    assert exc.value.code == "NOT_FOUND" and not missing.parent.exists()
    old = tmp_path / "old.synthetic.sqlite3"
    requests, _ = frozen_m4(old)
    original = old.read_bytes()
    with pytest.raises(ContractError) as exc:
        analytics.report(old, as_of=AS_OF)
    assert exc.value.code == "DATABASE_NOT_INITIALIZED" and old.read_bytes() == original
    storage.initialize(old)
    analytics.report(old, as_of=AS_OF)
    for request, response in requests:
        assert submit(old, request) == response


def test_default_as_of_reads_clock_once_and_human_summary(golden, monkeypatch):
    calls = []
    def now():
        calls.append(1)
        return AS_OF
    monkeypatch.setattr(service, "now", now)
    assert analytics.report(golden[0])["result"] == report(golden)
    assert calls == [1]
    output = cli(golden, "analytics", "report", "--as-of", AS_OF, json_mode=False)
    assert output.returncode == 0 and "今天尚未结束" in output.stdout
    assert "记录投入 195.00 分钟" in output.stdout and "取消 2" in output.stdout
    assert "无数据" in output.stdout and "最新修订" in output.stdout


def test_every_section_coverage_reconciles(golden):
    for evidence in (None, ["unknown"], ["confirmed"], ["unknown", "confirmed"]):
        r = report(golden, evidence=evidence)
        for block in [r["totals"], *r["modules"]]:
            for kind in analytics.SPECS:
                c = block[kind]["coverage"]
                assert c["latest_records"] == c["included_records"] + sum(c["exclusions"].values())
                assert c["revision_rows"] == c["latest_records"] + c["superseded_revisions"]
                assert sum(c["evidence_counts"].values()) == c["latest_records"]
                assert sum(c["included_evidence_counts"].values()) == c["included_records"]


def test_interval_endpoints_paused_gap_and_closed_end_clipped_at_as_of(world):
    record_session(world, [("2026-11-10T23:00:00+08:00", "2026-11-11T00:00:00+08:00")])
    record_session(world, [("2026-11-17T12:00:00+08:00", "2026-11-17T13:00:00+08:00")])
    record_session(world, [("2026-11-17T11:30:00+08:00", "2026-11-17T12:30:00+08:00")])
    current = start_session(world, "2026-11-10T23:00:00+08:00")
    submit(world[0], action(current, "pause", action_at="2026-11-11T00:00:00+08:00"))
    result = report(world)["totals"]["sessions"]
    assert result["record_count"] == 1 and result["closed_minutes"] == "30.00"
    assert result["provisional_status"] == "no_data" and result["closed_status"] == "data"
    assert result["coverage"]["exclusions"]["outside_window"] == 3


def test_running_open_before_window_and_later_start_exclusion(world):
    current = start_session(world, "2026-11-10T23:00:00+08:00")
    before = snapshot(world[0])
    result = report(world)["totals"]["sessions"]
    assert result["provisional_microseconds"] == (6 * 24 + 12) * 3_600_000_000
    assert result["closed_status"] == "no_data" and result["provisional_status"] == "data"
    assert snapshot(world[0]) == before
    # The current open interval starts after a deliberately earlier as_of; no negative/provisional inference.
    early = report(world, as_of="2026-11-10T22:00:00+08:00")["totals"]["sessions"]
    assert early["record_count"] == 0 and early["provisional_status"] == "no_data"
    assert service.list_work_records(world[0], "session")["result"] == [current]


def test_round_half_up_once_not_sum_of_rounded_days(world):
    record_session(world, [("2026-11-16T23:59:59.850000+08:00", "2026-11-17T00:00:00.150000+08:00")])
    result = report(world)["totals"]["sessions"]
    assert result["closed_microseconds"] == 300_000 and result["closed_minutes"] == "0.01"
    daily = {r["date"]: r for r in result["daily"]}
    assert daily["2026-11-16"]["closed_minutes"] == daily["2026-11-17"]["closed_minutes"] == "0.00"
    assert result["closed_intervals"] == 1
    assert daily["2026-11-16"]["closed_intervals"] == daily["2026-11-17"]["closed_intervals"] == 1


@pytest.mark.parametrize("zone,as_of,day,hours", [
    ("America/Sao_Paulo", "2018-11-05T12:00:00-02:00", "2018-11-04", 23),
    ("Pacific/Apia", "2011-12-31T12:00:00+14:00", "2011-12-30", 0)])
def test_midnight_gap_and_skipped_calendar_day(world, zone, as_of, day, hours):
    window = report(world, as_of=as_of, timezone_name=zone)["window"]
    bucket = next(d for d in window["dates"] if d["date"] == day)
    assert analytics.microseconds(analytics.utc(bucket["end_at"]) - analytics.utc(bucket["start_at"])) == hours * 3_600_000_000


def test_metric_last_ties_text_false_and_no_data_for_all_strategies(world, monkeypatch):
    db, parent, module, config = world
    one = submit(db, metric(world, index=3, value="first", occurred_at="2026-11-16T00:00:00Z"))["result"]
    monkeypatch.setattr(service, "now", lambda: "2026-11-21T00:00:00Z")
    two = submit(db, metric(world, index=3, value="", occurred_at="2026-11-16T00:00:00Z"))["result"]
    group = report(world)["totals"]["metrics"]["groups"][0]
    assert group["aggregate"] == {"status": "data", "value": "", "observation_id": two["observation_id"]}
    # Stable ID resolves a full timestamp tie, independent of input order.
    tied = [dict(one, recorded_at=two["recorded_at"]), two]
    expected = max(tied, key=lambda r: r["observation_id"])
    assert analytics.aggregate(tied, "last")["observation_id"] == expected["observation_id"]
    for operation in ("sum", "mean", "min", "max", "count", "last", "none"):
        assert analytics.aggregate([], operation) == {"status": "no_data", "value": None}


def test_metric_uses_own_occurrence_not_linked_activity(world):
    event = submit(world[0], activity(world, occurred_at="2026-10-01T00:00:00Z"))["result"]
    submit(world[0], metric(world, event_id=event["event_id"], event_revision=1,
                           occurred_at="2026-11-16T00:00:00Z"))
    totals = report(world)["totals"]
    assert totals["activities"]["record_count"] == 0 and totals["metrics"]["record_count"] == 1


def test_metric_decimal_sum_and_numeric_range(world):
    for value in (0.1, 0.2):
        submit(world[0], metric(world, value=value, occurred_at="2026-11-16T00:00:00Z"))
    assert report(world)["totals"]["metrics"]["groups"][0]["aggregate"]["value"] == 0.3
    with pytest.raises(ContractError, match="numeric range"):
        analytics.aggregate([{"value": 1e308}, {"value": 1e308}, {"value": 0.5}], "sum")


def test_direct_datetime_offset_validation_and_no_data_human(world):
    from datetime import timedelta
    with pytest.raises(ContractError, match="whole minutes"):
        report(world, as_of=datetime(2026, 11, 17, tzinfo=timezone(timedelta(seconds=30))))
    text = analytics.human_summary(report(world))
    assert "记录投入 无数据" in text and "临时投入 无数据" in text and "N/A" in text
    assert "记录投入 0.00" not in text


@pytest.mark.parametrize("large,small", [(1e200, 1e-200), (1e308, 1e-308)])
def test_numeric_cancellation_retains_small_facts(large, small):
    records = [{"value": value} for value in (large, small, -large)]
    assert analytics.aggregate(records, "sum") == {"status": "data", "value": small}
    assert analytics.aggregate(records, "mean")["value"] == pytest.approx(small / 3, rel=1e-15, abs=0)


def test_current_session_correction_selected_once_and_exchange_keeps_report(golden, tmp_path):
    source = golden[0]
    current = service.list_work_records(source, "session")["result"]
    terminal = next(r for r in current if r["workflow_status"] == "ended")
    # Explicit metadata revision preserves all interval facts; analytics counts it only once.
    from test_m5 import metadata
    submit(source, metadata(terminal, title="合成更正标题"))
    before = report(golden)
    assert before["totals"]["sessions"]["coverage"]["superseded_revisions"] == 1
    bundle = tmp_path / "full.synthetic.jsonl"
    exchange.export_bundle(source, bundle)
    target = tmp_path / "restored.synthetic.sqlite3"
    storage.initialize(target)
    exchange.import_bundle(target, bundle)
    restored_world = (target, *golden[1:])
    assert report(restored_world) == before
    exchange.import_bundle(target, bundle)
    assert report(restored_world) == before
