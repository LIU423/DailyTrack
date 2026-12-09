"""M12-A local acceptance with synthetic plans and temporary stores."""

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from life_os import planning, service
from life_os.contracts import ContractError
from test_m3 import activity, correct, records, snapshot, submit, world


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "examples/elastic-planning.synthetic.json"
DISPLAY_CASES = json.loads((ROOT / "examples/elastic-planning-projection.synthetic.json").read_text(encoding="utf-8"))
DAY = "2025-07-03"
CUTOFF = "2025-07-03T11:00:00Z"
REVISED_FOCUS = "dailytrack:focus:v1:2025-07-03:2:00000000-0000-4000-8000-000000000004"


@pytest.fixture
def manifest():
    return planning.load_manifest(MANIFEST.read_text(encoding="utf-8"))


def confirmed(world, reference=REVISED_FOCUS, *, occurred="2025-07-03T13:00:00+08:00",
              confirmed_at="2025-07-03T05:01:00Z", completion="complete"):
    return activity(world, occurred_at=occurred, completion_status=completion, evidence_status="confirmed",
                    confirmation={"actor": "synthetic user", "confirmed_at": confirmed_at,
                                  "statement": "synthetic explicit confirmation", "reference": reference})


def focus_status(world, manifest, cutoff=CUTOFF, day=DAY):
    return planning.preview(world[0], manifest, day=day, as_of=cutoff)["focus_status"]


@pytest.fixture
def display_world(world, monkeypatch):
    for reference, occurred, timestamp, completion in (
        ("dailytrack:focus:v1:2025-07-03:1:00000000-0000-4000-8000-000000000003",
         "2025-07-03T10:00:00+08:00", "2025-07-03T02:01:00Z", "complete"),
        (REVISED_FOCUS, "2025-07-03T15:30:00+08:00", "2025-07-03T07:31:00Z", "complete"),
        ("dailytrack:focus:v1:2025-07-04:1:00000000-0000-4000-8000-000000000005",
         "2025-07-04T18:00:00+08:00", "2025-07-04T10:01:00Z", "incomplete"),
    ):
        monkeypatch.setattr(service, "now", lambda: timestamp)
        submit(world[0], confirmed(world, reference, occurred=occurred, confirmed_at=timestamp, completion=completion))
    return world


@pytest.mark.parametrize("case", DISPLAY_CASES, ids=[item["case"] for item in DISPLAY_CASES])
def test_frozen_display_cases(display_world, manifest, case):
    expected = case["projection"]
    plan = None if case["case"] == "legacy_without_plan_manifest" else manifest
    assert planning.preview(display_world[0], plan, day=expected["date"], as_of=expected["as_of"]) == expected
    zone = ZoneInfo(expected["timezone"])
    as_of = datetime.fromisoformat(expected["as_of"]).astimezone(zone)
    render_at = datetime.fromisoformat(case["render_at"]).astimezone(zone)
    current = (expected["day_mode"] is not None and as_of <= render_at
               and expected["date"] == as_of.date().isoformat() == render_at.date().isoformat())
    assert current == case["use_for_today"]


def test_rest_boundaries_override_preferences_and_leave_actual_activity(world, manifest, monkeypatch):
    db = world[0]
    manifest.weekly = {"sat": "rest", "wed": "rest"}
    assert planning.preview(db, manifest, day="2025-06-28", as_of=CUTOFF)["day_mode"] == "rest"
    manifest.exceptions.append(planning.ScheduleException(start_date="2025-06-28", end_date="2025-06-28", mode="work"))
    manifest.exceptions.append(manifest.exceptions[1])  # An identical overlap is harmless.
    assert planning.preview(db, manifest, day="2025-06-28", as_of=CUTOFF)["day_mode"] == "work"
    monkeypatch.setattr(service, "now", lambda: "2025-06-30T10:00:00Z")
    receipt = submit(db, confirmed(world, occurred="2025-06-30T10:00:00+08:00",
                                   confirmed_at="2025-06-30T10:00:00Z"))
    before = snapshot(db)
    for day in ("2025-06-29", "2025-06-30", "2025-07-01"):
        result = planning.preview(db, manifest, day=day, as_of=CUTOFF)
        assert (result["focus_status"], result["focus"], result["plan_revision"]) == ("rest", None, None)
    assert records(db, "activity")[0]["event_id"] == receipt["result"]["event_id"]
    assert snapshot(db) == before


def test_opt_in_weekend_no_rollover_and_conflicting_exception(world, manifest):
    db = world[0]
    assert planning.preview(db, manifest, day="2025-06-28", as_of=CUTOFF)["day_mode"] == "work"
    assert focus_status(world, manifest, day="2025-07-02") == "unplanned"
    assert focus_status(world, manifest, day="2025-07-05") == "unknown"
    manifest.exceptions.append(planning.ScheduleException(start_date="2025-06-30", end_date="2025-06-30", mode="work"))
    result = planning.preview(db, manifest, day="2025-06-30", as_of=CUTOFF)
    assert (result["day_mode"], result["focus_status"], result["warnings"]) == (None, "unknown", ["conflicting_schedule"])


@pytest.mark.parametrize("changes", [
    {"reference": None},
    {"reference": REVISED_FOCUS.replace(":2:", ":1:")},
    {"reference": REVISED_FOCUS[:-1] + "7"},
    {"reference": "unrelated note " + REVISED_FOCUS},
    {"occurred": "2025-07-03T00:01:00+09:00"},  # July 2 in the reporting zone.
    {"occurred": "2025-07-03T11:55:00+08:00", "confirmed_at": "2025-07-03T03:59:59Z"},
    {"occurred": None},
    {"confirmed_at": "2025-07-03T04:59:59Z"},
    {"confirmed_at": "2025-07-03T11:01:00Z"},
    {"completion": "partial"},
    {"completion": "unknown"},
    {"completion": None},
])
def test_only_exact_confirmed_completion_is_used(world, manifest, monkeypatch, changes):
    monkeypatch.setattr(service, "now", lambda: "2025-07-03T09:00:00Z")
    submit(world[0], confirmed(world, **changes))
    assert focus_status(world, manifest) == "unknown"


def test_staged_unverified_and_verified_without_confirmation_do_not_count(world, manifest, monkeypatch):
    monkeypatch.setattr(service, "now", lambda: "2025-07-03T09:00:00Z")
    staged = confirmed(world)
    assert focus_status(world, manifest) == "unknown"
    staged["provenance"]["source_ref"] = REVISED_FOCUS
    staged["payload"].update(evidence_status="unverified", confirmation=None)
    submit(world[0], staged)
    verification = {"actor": "synthetic tool", "verified_at": "2025-07-03T09:00:00Z",
                    "reference": REVISED_FOCUS, "content_revision": 1}
    submit(world[0], activity(world, occurred_at="2025-07-03T13:00:00+08:00", completion_status="complete",
                              evidence_status="verified", verification=verification))
    assert focus_status(world, manifest) == "unknown"


def test_switch_can_explicitly_confirm_an_earlier_same_day_delivery(world, manifest, monkeypatch):
    monkeypatch.setattr(service, "now", lambda: "2025-07-03T09:00:00Z")
    submit(world[0], confirmed(world, occurred="2025-07-03T11:55:00+08:00"))
    assert focus_status(world, manifest) == "complete"


def test_late_confirmation_and_retry_correct_only_the_original_day(world, manifest, monkeypatch):
    db = world[0]
    request = confirmed(world, confirmed_at="2025-07-04T03:00:00Z")
    monkeypatch.setattr(service, "now", lambda: "2025-07-04T03:10:00Z")
    first = submit(db, request)
    assert focus_status(world, manifest, "2025-07-04T03:09:59Z") == "unknown"
    assert focus_status(world, manifest, "2025-07-04T03:10:00Z") == "complete"
    assert focus_status(world, manifest, "2025-07-04T03:10:00Z", day="2025-07-04") == "unknown"
    before = snapshot(db)
    assert submit(db, request) == first
    assert snapshot(db) == before


def test_latest_visible_correction_and_conflicting_evidence(world, manifest, monkeypatch):
    db = world[0]
    monkeypatch.setattr(service, "now", lambda: "2025-07-03T07:00:00Z")
    done = submit(db, confirmed(world))["result"]
    monkeypatch.setattr(service, "now", lambda: "2025-07-03T07:30:00Z")
    submit(db, confirmed(world, completion="incomplete"))
    assert focus_status(world, manifest, "2025-07-03T07:29:59Z") == "complete"
    result = planning.preview(db, manifest, day=DAY, as_of="2025-07-03T07:30:00Z")
    assert (result["focus_status"], result["warnings"]) == ("unknown", ["conflicting_evidence"])
    monkeypatch.setattr(service, "now", lambda: "2025-07-03T08:00:00Z")
    submit(db, correct(done, "activity", evidence_status="unknown", confirmation=None))
    assert focus_status(world, manifest) == "incomplete"


def test_reporting_zone_uses_original_instant_across_dst(world, monkeypatch):
    day = "2025-03-09"
    local = planning.load_manifest(json.dumps({"schema_version": 1, "timezone": "America/New_York", "plans": [
        {"date": day, "revision": 1, "issued_at": "2025-03-09T00:00:00-05:00",
         "focus": {"delivery_id": "00000000-0000-4000-8000-000000000004", "label": "Sample delivery"}},
    ]}))
    reference = planning.focus_reference(local.plans[0])
    monkeypatch.setattr(service, "now", lambda: "2025-03-10T04:15:00Z")
    submit(world[0], confirmed(world, reference, occurred="2025-03-10T04:00:00Z", confirmed_at="2025-03-10T04:15:00Z"))
    assert focus_status(world, local, "2025-03-10T04:15:00Z", day) == "unknown"
    submit(world[0], confirmed(world, reference, occurred="2025-03-10T03:59:59Z", confirmed_at="2025-03-10T04:15:00Z"))
    assert focus_status(world, local, "2025-03-10T04:15:00Z", day) == "complete"
    assert planning.preview(world[0], local, as_of="2025-03-10T03:59:59Z")["date"] == day
    assert planning.preview(world[0], local, as_of="2025-03-10T04:00:00Z")["date"] == "2025-03-10"


def test_manifest_replays_identical_revisions_and_rejects_conflicts():
    raw = json.loads(MANIFEST.read_text(encoding="utf-8"))
    raw["plans"].append(raw["plans"][0])
    assert len(planning.load_manifest(json.dumps(raw)).plans) == len(raw["plans"]) - 1
    raw["plans"][-1] = dict(raw["plans"][0], focus=None)
    with pytest.raises(ContractError, match="share a date and revision") as exc:
        planning.load_manifest(json.dumps(raw))
    assert exc.value.code == "CONFLICT"


@pytest.mark.parametrize("key,value", [
    ("schema_version", True),
    ("timezone", "Mars/Olympus"),
    ("weekly", {"mon": "holiday"}),
    ("exceptions", [{"start_date": "2025-07-04", "end_date": "2025-07-03", "mode": "rest"}]),
    ("plans", [{"date": "20250703", "revision": 1, "issued_at": "2025-07-03T00:00:00Z", "focus": None}]),
    ("plans", [{"date": DAY, "revision": 1, "issued_at": "2025-07-03T00:00:00", "focus": None}]),
    ("plans", [{"date": DAY, "revision": rev, "issued_at": "2025-07-03T00:00:00Z", "focus": None} for rev in (1, 2)]),
    ("plans", [{"date": DAY, "revision": 1, "issued_at": "2025-07-03T00:00:00Z", "focus": []}]),
])
def test_manifest_rejects_invalid_calendar_or_identity(key, value):
    data = {"schema_version": 1, "timezone": "Asia/Shanghai", key: value}
    with pytest.raises(ValueError):
        planning.load_manifest(json.dumps(data))


def test_missing_database_and_legacy_data_do_not_create_storage(tmp_path, manifest):
    db = tmp_path / "life-os.sqlite3"
    unavailable = planning.preview(db, manifest, day=DAY, as_of=CUTOFF)
    assert (unavailable["focus_status"], unavailable["warnings"]) == ("unknown", ["evidence_unavailable"])
    legacy = planning.preview(db, as_of=CUTOFF)
    assert (legacy["day_mode"], legacy["focus"], legacy["focus_status"]) == (None, None, "unknown")
    assert not db.exists()
    with pytest.raises(ContractError) as exc:
        planning.load_manifest('{"schema_version":2,"timezone":"UTC"}')
    assert exc.value.code == "UNSUPPORTED_VERSION"


def test_real_cli_submits_exact_link_and_previews_read_only(world):
    db = world[0].with_name("life-os.sqlite3")
    world[0].rename(db)
    env = {**os.environ, "LIFE_OS_DATA_DIR": str(db.parent), "PYTHONPATH": str(ROOT / "src")}

    def cli(*args, request=None):
        process = subprocess.run([sys.executable, "-m", "life_os", "--json", *args], cwd=ROOT, env=env,
                                 input=request, encoding="utf-8", capture_output=True, check=True)
        return json.loads(process.stdout)

    preview = ("planning", "preview", "--plan", str(MANIFEST), "--date", DAY, "--as-of")
    before = cli(*preview, CUTOFF)["result"]
    assert before["focus_status"] == "unknown"
    request = json.dumps(confirmed(world, before["focus"]["evidence_ref"]))
    receipt = cli("submit", "-", request=request)
    assert cli("submit", "-", request=request) == receipt
    stored = db.read_bytes()
    assert cli(*preview, CUTOFF)["result"] == before
    assert cli(*preview, receipt["recorded_at"])["result"]["focus_status"] == "complete"
    assert db.read_bytes() == stored
