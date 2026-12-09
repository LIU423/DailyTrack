"""Regression coverage for staging, replay, and approved planning publication."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest

from life_os import notion_api as api, notion_dashboard, planning
from life_os.contracts import ContractError
from test_m3 import records, snapshot
from test_m11 import NOW, state, world

DAY = "2026-11-23"
OCCURRED = "2026-11-23T13:30:00+08:00"
CONFIRMED = "2026-11-23T05:40:00Z"
ISSUED = "2026-11-23T05:41:00Z"


@pytest.fixture
def configured(world, tmp_path):
    db, _parent, module, adapter, fake = world
    config = adapter.config
    config.destination.widget_state_page_id = str(uuid4())
    config.destination.advice_data_source_id = str(uuid4())
    fake.register_dashboard(config.destination.widget_state_page_id)
    plan = tmp_path / "planning.local.json"
    config.planning_manifest = plan.name
    adapter.config_path = tmp_path / "notion.local.json"
    source = {"schema_version": 1, "timezone": config.scope.timezone, "plans": [
        {"date": DAY, "revision": 1, "issued_at": "2026-11-23T05:00:00Z",
         "focus": {"delivery_id": str(uuid4()), "label": "Synthetic focus"}},
    ]}
    plan.write_text(json.dumps(source), encoding="utf-8")
    reference = planning.preview(db, adapter.load_plan(), as_of=NOW)["focus"]["evidence_ref"]
    return db, module, adapter, fake, plan, source, reference


def stage(fake, reference, **changes):
    page = fake.stage(**{
        "occurred_at": OCCURRED, "occurrence_basis": "reported", "evidence_status": "confirmed",
        "confirmed_at": CONFIRMED, "issued_at": ISSUED, "completion_status": "complete", **changes,
    })
    fake.apply(page, api.encode_properties({"focus_ref": reference}, api.FOCUS_PROPERTIES))
    return page


def widget(adapter, fake):
    block, = fake.blocks[adapter.config.destination.widget_state_page_id]
    return block["id"], json.loads("".join(part["text"]["content"] for part in block["code"]["rich_text"]))


def test_exact_focus_survives_ack_retry_and_widget_updates_in_place(configured):
    db, module, adapter, fake, _plan, _source, ref = configured
    extra = stage(fake, None)
    partial = stage(fake, ref, completion_status="partial")
    assert adapter.sync()["complete"]
    first_id, first = widget(adapter, fake)
    assert first["planning"]["focus_status"] == "unknown"
    assert state(extra) == state(partial) == api.IMPORTED

    receipt = stage(fake, ref)
    assert planning.preview(db, adapter.load_plan(), as_of=NOW)["focus_status"] == "unknown"
    real_update = fake.update

    def fail_before_ack(page_id, *args, **kwargs):
        if page_id == receipt["id"]:
            raise api.NotionError("NOTION_NETWORK", "synthetic offline")
        return real_update(page_id, *args, **kwargs)

    fake.update = fail_before_ack
    interrupted = adapter.sync()
    assert interrupted["pull"]["error"]["code"] == "NOTION_NETWORK"
    assert state(receipt) == api.STAGED and interrupted["push"] is None
    before = snapshot(db)
    fake.update = real_update
    assert adapter.sync()["complete"]
    assert snapshot(db) == before and state(receipt) == api.IMPORTED
    event = next(item for item in records(db, "activity") if item["completion_status"] == "complete"
                 and item["confirmation"]["reference"] == ref)
    assert event["provenance"]["source_ref"].startswith("inbox:")
    second_id, second = widget(adapter, fake)
    assert second_id == first_id and second["planning"]["focus_status"] == "complete"
    assert module not in json.dumps(second) and "confirmed_at" not in json.dumps(second)
    assert adapter.sync()["pull"]["rows"] == []
    assert snapshot(db) == before


@pytest.mark.parametrize(("changes", "error"), [
    ({"occurred_at": "2026-11-22T23:00:00+08:00"}, "local_rejected"),
    ({"confirmed_at": "2026-11-23T04:40:00Z"}, "local_rejected"),
    ({"evidence_status": "unverified", "confirmed_at": None}, "invalid_row"),
    ({"reference": "personal notes and arbitrary text"}, "invalid_row"),
    ({"reference_uuid": True}, "local_rejected"),
])
def test_rejects_links_without_eligible_confirmation(configured, changes, error):
    db, _module, adapter, fake, _plan, _source, ref = configured
    overrides = dict(changes)
    ref = overrides.pop("reference", ref)
    if overrides.pop("reference_uuid", False):
        ref = ref.rsplit(":", 1)[0] + ":" + str(uuid4())
    page = stage(fake, ref, **overrides)
    before = snapshot(db)
    result = adapter.import_staged_changes()
    assert result["complete"] and state(page) == api.REVIEW and result["rows"][0]["error_code"] == error
    assert snapshot(db) == before


def test_invalid_manifest_retains_retryable_link_and_publishes_legacy_stat_fields(configured):
    _db, _module, adapter, fake, plan, _source, ref = configured
    plan.write_text('{"schema_version": 99}', encoding="utf-8")
    report = adapter.push()
    assert report["complete"] and report["planning_status"] == "unavailable"
    _, data = widget(adapter, fake)
    assert "planning" not in data and "summary_30d" in data
    page = stage(fake, ref)
    report = adapter.import_staged_changes()
    assert not report["complete"] and report["error"]["code"] == "NOTION_PLANNING_UNAVAILABLE"
    assert state(page) == api.STAGED


def test_private_approved_scope_and_preview_prompt(configured):
    db, _module, adapter, fake, plan, source, ref = configured
    page = stage(fake, ref)
    assert adapter.import_staged_changes()["complete"] and state(page) == api.IMPORTED
    adapter.config.scope.summary_approved = False
    assert adapter.push()["complete"]
    _, published = widget(adapter, fake)
    assert published["planning"]["focus_status"] == "unknown"
    assert planning.preview(db, adapter.load_plan(), as_of=NOW)["focus_status"] == "complete"
    preview = notion_dashboard.build_prompt(db, adapter.config, template="planning")["prompt"]
    assert "只读／预演" in preview and "focus_ref" in preview
    writable = notion_dashboard.build_prompt(db, adapter.config, template="planning",
                                            enable_writes=True, config_path=adapter.config_path)["prompt"]
    assert "显式启用写入" in writable
    assert ref not in writable and str(plan) not in writable

    candidate = plan.with_name("candidate.local.json")
    original = deepcopy(source)
    source["plans"][0]["focus"]["label"] = "silently replaced"
    candidate.write_text(json.dumps(source), encoding="utf-8")
    with pytest.raises(ContractError, match="Preserve"):
        planning.apply_manifest(plan, candidate)
    assert json.loads(plan.read_text(encoding="utf-8")) == original
