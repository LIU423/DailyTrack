"""Exercise the Inbox and catch-up through temporary SQLite and simulated Notion."""

import json
import sqlite3
import sys
from contextlib import closing
from copy import deepcopy
from uuid import uuid4

import pytest

from life_os import cli, exchange, notion, notion_api as api, notion_inbox, projection, service, storage
from life_os.contracts import ContractError
from test_m3 import correct, envelope, mutate, records, snapshot, submit
from test_m10 import FakeNotion

NOW = "2026-11-23T06:00:42.123987Z"
FIRST_IMPORT = "2026-11-23T06:00:00.000Z"
ISSUED = "2026-11-22T23:15:00Z"


class FakeInboxNotion(FakeNotion):
    def __init__(self, config):
        super().__init__(config.destination)
        self.inbox = config.inbox.data_source_id
        self.tables[self.inbox] = []
        self.lose_ack_response = False
        self.inbox_schema = {key: {"type": kind} for key, kind in api.PROPERTIES[api.INBOX].items()}
        for key, choices in api.SELECTS[api.INBOX].items():
            self.inbox_schema[key]["select"] = {"options": [
                {"name": choice, "id": str(uuid4()), "color": "default"} for choice in sorted(choices)
            ]}
        if config.inbox.auto_promote:
            self.update_data_source(self.inbox, {
                "command_type": {"select": {"options": [
                    *self.inbox_schema["command_type"]["select"]["options"], {"name": api.PROMOTE_COMMAND}
                ]}},
                **{key: {kind: {}} for key, kind in api.PROMOTE_PROPERTIES.items()},
            })
            self.calls.clear()

    def schema(self, destination):
        if destination != self.inbox:
            return super().schema(destination)
        self.calls.append(("schema", destination))
        props = deepcopy(self.inbox_schema)
        if self.schema_override:
            props["status"]["select"]["options"].pop()
        return {"object": "data_source", "id": destination, "properties": props}

    def update_data_source(self, destination, properties):
        assert destination == self.inbox
        self.calls.append(("update_data_source", destination, deepcopy(properties)))
        for key, value in properties.items():
            kind, = value.keys()
            self.inbox_schema[key] = {"type": kind, **deepcopy(value)}

    def query(self, destination, *, source_id=None, cursor=None, staged=False):
        if not staged:
            return super().query(destination, source_id=source_id, cursor=cursor)
        self.calls.append(("staged", destination, cursor))
        candidates = [page for page in self.tables[destination] if state(page) == api.STAGED]
        start = int(cursor or 0)
        more = start + 1 < len(candidates)
        response = {"results": deepcopy(candidates[start:start + 1]), "has_more": more,
                    "next_cursor": str(start + 1) if more else None}
        if self.incomplete == (destination, "staged", cursor):
            response.update(request_status={"type": "incomplete"})
        return response

    def update(self, page_id, properties=None, *, icon=None):
        if page_id in self.pages:
            return super().update(page_id, properties, icon=icon)
        # Real Notion date properties preserve UTC minutes and return a numeric offset.
        properties = deepcopy(properties)
        for value in properties.values():
            date = value.get("date")
            if date is not None:
                date["start"] = projection.minutes(projection.timestamp(date["start"])).replace("Z", "+00:00")
        super().update(page_id, properties, icon=icon)
        for destination, rows in self.tables.items():
            for page in rows:
                if page["id"] == page_id:
                    if destination == self.inbox and self.lose_ack_response:
                        self.lose_ack_response = False
                        raise api.NotionError("NOTION_RESPONSE", "synthetic lost response")
                    return deepcopy(page)

    def stage(self, sid=None, **overrides):
        sid = "inbox:" + str(uuid4()) if sid is None else sid
        return self.add(self.inbox, api.encode(api.INBOX, {
            "title": sid, "schema_version": 1, "source_id": sid, "command_type": "activity.record",
            "route_key": "synthetic", "issued_at": ISSUED, "occurred_at": "2026-11-22T22:00:00+08:00",
            "occurrence_basis": "date_convention", "completion_status": None, "evidence_status": "unverified",
            "confirmed_at": None, "status": api.STAGED, "command_id": None, "imported_at": None,
            "error_code": None, **overrides,
        }))

    def stage_promotion(self, sid=None, **overrides):
        extra = {key: overrides.pop(key, None) for key in api.PROMOTE_PROPERTIES}
        page = self.stage(sid, **{
            "command_type": api.PROMOTE_COMMAND, "title": "Walking", "route_key": "walking",
            "issued_at": "2026-11-23T04:00:00Z", "confirmed_at": "2026-11-23T04:00:00Z",
            "occurred_at": None, "occurrence_basis": None, "evidence_status": "confirmed",
            **overrides,
        })
        self.apply(page, api.encode_properties(extra, api.PROMOTE_PROPERTIES))
        return page


def value(page, key):
    return api.value_of(page["properties"], key, api.PROPERTIES[api.INBOX][key])


def state(page):
    return value(page, "status")


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "now", lambda: NOW)
    db = tmp_path / "life-os.sqlite3"
    storage.initialize(db)
    parent = mutate(db, "create", name="Synthetic parent", parent_id=None)["id"]
    module = mutate(db, "create", name="Synthetic module", parent_id=parent)["id"]
    event = str(uuid4())
    mutate(db, "configure", module_id=module, config={"event_types": [{"id": event, "name": "Synthetic event"}]})
    config = projection.Config(live_enabled=True, scope={
        "timezone": "Asia/Shanghai", "summary_approved": True, "summary_module_ids": [module],
        "directory": {module: {"source_id": "module:" + str(uuid4()), "alias": "Synthetic alias"}},
        "sensitive_branch_ids": [], "sensitive_history_ids": [],
    }, destination={"modules_data_source_id": str(uuid4()), "summary_data_source_id": str(uuid4())}, inbox={
        "data_source_id": str(uuid4()), "routes": {"synthetic": {
            "module_id": module, "event_type_id": event, "definition_revision": 1,
            "confirmer_alias": "Synthetic confirmer", "timezone": "Asia/Shanghai", "enabled": True,
        }},
    })
    fake = FakeInboxNotion(config)
    adapter = notion.Adapter(db, config, client=fake, state_path=tmp_path / "notion.state.local.json")
    return db, parent, module, adapter, fake


def test_backlog_sorted_and_sync_publishes_then_generates_html(world, tmp_path):
    db, _, _, adapter, fake = world
    latest = fake.stage(issued_at="2026-11-23T05:00:00Z", occurred_at=None, occurrence_basis="unknown")
    second = fake.stage("inbox:22222222-2222-4222-8222-222222222222", issued_at="2026-11-21T05:00:00Z",
                        occurred_at="2026-11-20T21:20:00.001+05:30", occurrence_basis="reported",
                        completion_status="unknown")
    first = fake.stage("inbox:11111111-1111-4111-8111-111111111111", issued_at="2026-11-21T05:00:00Z",
                       occurred_at="2026-11-19T22:00:00+08:00", evidence_status="confirmed",
                       confirmed_at="2026-11-21T04:59:00Z", completion_status="complete")
    html = tmp_path / "report.html"
    result = adapter.sync(html=html)
    assert result["complete"] and result["push"]["summary_status"] == "confirmed" and html.is_file()
    assert projection.timestamp(result["html"]["as_of"]) == projection.timestamp(FIRST_IMPORT)
    assert [row["page_id"] for row in result["pull"]["rows"]] == [p["id"] for p in (first, second, latest)]
    assert all(state(page) == api.IMPORTED for page in (first, second, latest))
    assert all(value(page, "imported_at") == FIRST_IMPORT for page in (first, second, latest))
    assert all(value(page, "command_id") == value(page, "source_id").removeprefix("inbox:")
               for page in (first, second, latest))
    writes = fake.writes()
    assert all(set(properties) == {"status", "command_id", "imported_at", "error_code"}
               for _, destination, properties in writes[:3] if destination == fake.inbox)
    assert [destination for _, destination, _ in writes[:3]] == [fake.inbox] * 3
    assert ("staged", fake.inbox, "2") in fake.calls
    facts = {record["command_id"]: record for record in records(db, "activity")}
    assert all(fact["recorded_at"] == NOW for fact in facts.values())
    activity = facts[value(first, "command_id")]
    assert activity["provenance"]["source_ref"] == value(first, "source_id") + ":date_convention"
    assert activity["confirmation"] == {"actor": "Synthetic confirmer", "confirmed_at": "2026-11-21T04:59:00Z",
                                        "reference": value(first, "source_id"), "statement": None}
    assert facts[value(second, "command_id")]["occurred_offset"] == "+05:30"
    assert facts[value(latest, "command_id")]["completion_status"] is None
    for _, props in api.pages(fake, fake.destination.summary_data_source_id):
        row = api.decode(projection.SUMMARY, props)
        assert row["activity_count"] == 2 and row["completion_complete_count"] == 1
        assert row["as_of"] == FIRST_IMPORT
    before = snapshot(db)
    assert adapter.import_staged_changes()["rows"] == [] and snapshot(db) == before


def test_dry_run_checks_input_route_definition_and_no_writes(world, monkeypatch):
    db, _, _, adapter, fake = world
    ready = fake.stage()
    unknown = fake.stage(route_key="unapproved")
    invalid = fake.stage(evidence_status="confirmed")
    missing_revision = fake.stage(route_key="missing")
    adapter.config.inbox.routes["missing"] = adapter.config.inbox.routes["synthetic"].model_copy(
        update={"definition_revision": 42})
    before = db.read_bytes()
    monkeypatch.setattr(service, "submit", lambda *args, **kw: pytest.fail("dry-run called submit"))
    result = adapter.import_staged_changes(dry_run=True)
    assert result["complete"] and result["dry_run"]
    by_page = {row["page_id"]: row for row in result["rows"]}
    assert by_page[ready["id"]]["status"] == "would_import"
    assert by_page[unknown["id"]]["error_code"] == "route_unavailable"
    assert by_page[invalid["id"]]["error_code"] == "invalid_row"
    assert by_page[missing_revision["id"]]["error_code"] == "local_rejected"
    assert db.read_bytes() == before and not fake.writes() and not adapter.state_path.exists()


def test_duplicate_across_later_pages_preserves_successful_row(world):
    db, _, _, adapter, fake = world
    original = fake.stage()
    assert adapter.import_staged_changes()["complete"]
    receipt = deepcopy(original)
    before = snapshot(db)
    sid = value(original, "source_id")
    staged = fake.stage(sid)
    reviewed = fake.stage(sid, status=api.REVIEW, error_code="invalid_row")
    fake.tables[fake.inbox] = [staged, reviewed, original]
    assert adapter.import_staged_changes()["complete"]
    assert ("query", fake.inbox, sid, "2") in fake.calls
    assert all(state(row) == api.REVIEW and value(row, "error_code") == "duplicate_source_id"
               for row in (staged, reviewed))
    assert original == receipt and snapshot(db) == before


def test_multiple_staged_pages_with_same_id_create_no_receipt(world):
    db, _, _, adapter, fake = world
    first = fake.stage()
    second = fake.stage(value(first, "source_id"))
    reviewed = fake.stage(value(first, "source_id"), status=api.REVIEW, error_code="invalid_row")
    before = snapshot(db)
    preview = adapter.import_staged_changes(dry_run=True)
    assert preview["complete"] and sorted(row["page_id"] for row in preview["rows"]) == sorted(
        page["id"] for page in (first, second, reviewed))
    assert not fake.writes()
    assert adapter.import_staged_changes()["complete"]
    assert state(first) == state(second) == api.REVIEW
    assert value(first, "error_code") == value(second, "error_code") == "duplicate_source_id"
    assert snapshot(db) == before


def test_replay_original_receipt_after_failed_ack_and_retired_route(world, monkeypatch):
    db, parent, module, adapter, fake = world
    original = fake.stage()
    fake.fail_update = value(original, "source_id")
    failed = adapter.sync()
    assert failed["push"] is None and failed["pull"]["error"]["code"] == "NOTION_RESPONSE"
    assert state(original) == api.STAGED and len(records(db, "activity")) == 1
    assert not fake.tables[fake.destination.summary_data_source_id]
    monkeypatch.setattr(service, "now", lambda: "2026-11-24T00:12:34.567Z")
    mutate(db, "disable", module_id=parent)
    mutate(db, "configure", module_id=module, config={"event_types": []})
    adapter.config.inbox.routes["synthetic"].enabled = False
    new = fake.stage(issued_at="2026-11-23T00:00:00Z")
    before = snapshot(db)
    restarted = notion.Adapter(db, adapter.config, client=fake, state_path=adapter.state_path)
    fake.fail_update = None
    preview = restarted.import_staged_changes(dry_run=True)
    assert preview["rows"][0]["imported_at"] == FIRST_IMPORT and state(original) == api.STAGED
    assert restarted.sync()["complete"]
    assert state(original) == api.IMPORTED and value(original, "imported_at") == FIRST_IMPORT
    assert value(new, "error_code") == "route_unavailable" and snapshot(db) == before


def test_changed_canonical_request_conflicts_after_unconfirmed_ack(world):
    db, _, _, adapter, fake = world
    page = fake.stage()
    fake.drop_update = value(page, "source_id")
    assert adapter.import_staged_changes()["error"]["code"] == "NOTION_ACK_UNCONFIRMED"
    assert state(page) == api.STAGED and len(records(db, "activity")) == 1
    before = snapshot(db)
    fake.drop_update = None
    fake.apply(page, {"completion_status": {"select": {"name": "incomplete"}}})
    assert adapter.import_staged_changes()["complete"]
    assert value(page, "error_code") == "conflict" and snapshot(db) == before


@pytest.mark.parametrize("overrides", [
    {"issued_at": "2026-11-21"}, {"issued_at": "2026-11-21T22:00:00+08:00"},
    {"issued_at": "2026-11-21T14:00:00.0001Z"}, {"issued_at": "2026-11-21T14:00:01.000Z"},
    {"occurred_at": "2026-11-21T22:00:00.0001+08:00"},
    {"occurred_at": "2026-11-21T22:00:00+09:00"}, {"occurred_at": "2026-11-21T21:59:00+08:00"},
    {"occurred_at": "2026-02-30T22:00:00+08:00"}, {"occurrence_basis": "unknown"},
    {"occurred_at": None, "occurrence_basis": "reported"}, {"evidence_status": "confirmed"},
    {"confirmed_at": ISSUED}, {"evidence_status": "verified"}, {"completion_status": "verified"},
    {"schema_version": True}, {"title": None}, {"title": "   "}, {"title": "a" * 61},
    {"title": "line1\nline2"}, {"command_id": "unexpected"},
])
def test_invalid_rows_are_reviewed_without_domain_writes(world, overrides):
    db, _, _, adapter, fake = world
    page = fake.stage(**overrides)
    before = snapshot(db)
    assert adapter.import_staged_changes()["complete"]
    assert value(page, "error_code") == "invalid_row" and snapshot(db) == before
    assert value(page, "command_id") is None and value(page, "imported_at") is None


def test_invalid_source_id_is_not_propagated(world):
    _, _, _, adapter, fake = world
    page = fake.stage("synthetic unexpected text")
    report = adapter.import_staged_changes()
    assert report["complete"] and report["rows"][0]["source_id"] is None
    assert value(page, "error_code") == "invalid_row"
    assert "unexpected text" not in str(fake.calls) and "unexpected text" not in str(report)


def test_sensitive_branch_history_and_inactive_ancestor_excluded(world):
    db, parent, module, adapter, fake = world
    adapter.config.scope.sensitive_branch_ids.append(parent)
    branch = fake.stage()
    before = snapshot(db)
    assert adapter.import_staged_changes()["complete"]
    assert value(branch, "error_code") == "route_unavailable" and snapshot(db) == before
    mutate(db, "move", module_id=module, parent_id=None)
    adapter.config.scope.sensitive_history_ids.append(module)
    history = fake.stage()
    before = snapshot(db)
    assert adapter.import_staged_changes()["complete"]
    assert value(history, "error_code") == "route_unavailable" and snapshot(db) == before
    adapter.config.scope.sensitive_history_ids.clear()
    mutate(db, "move", module_id=module, parent_id=parent)
    adapter.config.scope.sensitive_branch_ids.clear()
    mutate(db, "disable", module_id=parent)
    inactive = fake.stage()
    before = snapshot(db)
    assert adapter.import_staged_changes()["complete"]
    assert value(inactive, "error_code") == "route_unavailable" and snapshot(db) == before


def test_sensitive_revocation_does_not_export_saved_success(world):
    db, parent, _, adapter, fake = world
    page = fake.stage()
    fake.fail_update = value(page, "source_id")
    assert not adapter.import_staged_changes()["complete"]
    assert len(records(db, "activity")) == 1 and state(page) == api.STAGED
    before = snapshot(db)
    fake.fail_update = None
    adapter.config.scope.sensitive_branch_ids.append(parent)
    assert adapter.import_staged_changes()["complete"]
    assert value(page, "error_code") == "route_unavailable" and value(page, "imported_at") is None
    assert snapshot(db) == before


def test_required_fields_in_pinned_definition_are_local_rejection(world):
    db, _, module, adapter, fake = world
    event = adapter.config.inbox.routes["synthetic"].event_type_id
    mutate(db, "configure", module_id=module, config={"event_types": [{"id": event, "name": "Synthetic event",
        "fields": [{"name": "example", "value_type": "text", "required": True}]}]})
    adapter.config.inbox.routes["synthetic"].definition_revision = 2
    page = fake.stage()
    assert adapter.sync()["complete"] and value(page, "error_code") == "local_rejected"
    assert not records(db, "activity")


@pytest.mark.parametrize("failure", ["schema", "staged", "source", "physical_repeat", "sqlite"])
def test_unresolved_pull_failures_block_publication(world, monkeypatch, failure):
    db, _, _, adapter, fake = world
    first = fake.stage(issued_at="2026-11-20T22:00:00Z")
    fake.stage()
    if failure == "schema":
        fake.schema_override = True
    elif failure == "staged":
        fake.incomplete = fake.inbox, "staged", "1"
    elif failure in ("source", "physical_repeat"):
        fake.tables[fake.inbox].append(deepcopy(first))
        fake.tables[fake.inbox][-1]["properties"]["status"]["select"]["name"] = api.REVIEW
        if failure == "source":
            fake.incomplete = fake.inbox, value(first, "source_id"), "1"
    else:
        def fail(*args, **kwargs):
            raise sqlite3.OperationalError("synthetic failure")

        monkeypatch.setattr(service, "submit", fail)
    before = snapshot(db)
    report = adapter.sync()
    assert not report["complete"] and report["pull"]["error"]
    assert report["push"] is report["html"] is None and not fake.writes()
    assert snapshot(db) == before


def test_lost_ack_response_after_patch_is_safe_on_next_sync(world):
    db, _, _, adapter, fake = world
    first = fake.stage()
    fake.lose_ack_response = True
    assert adapter.sync()["push"] is None and state(first) == api.IMPORTED
    before = snapshot(db)
    assert adapter.sync()["complete"] and snapshot(db) == before


@pytest.mark.parametrize("stage", ["push", "html"])
def test_push_or_html_failure_does_not_undo_inbox_receipt(world, tmp_path, stage):
    db, _, _, adapter, fake = world
    page = fake.stage()
    html = tmp_path / "local.html"
    if stage == "push":
        module_sid = next(iter(adapter.config.scope.directory.values())).source_id
        fake.incomplete = fake.destination.modules_data_source_id, module_sid, None
    else:
        html.write_text("synthetic existing file", encoding="utf-8")
    report = adapter.sync(html=html)
    assert not report["complete"] and report[stage]["error"]
    assert report["pull"]["complete"] and state(page) == api.IMPORTED
    assert len(records(db, "activity")) == 1 and value(page, "imported_at") == FIRST_IMPORT
    if stage == "push":
        assert report["html"] is None and not html.exists()
    else:
        assert report["push"]["complete"] and html.read_text(encoding="utf-8") == "synthetic existing file"


def test_cli_pull_preview_and_sync(world, tmp_path, monkeypatch, capsys):
    db, _, _, adapter, fake = world
    page = fake.stage()
    path = tmp_path / "notion.local.json"
    path.write_text(adapter.config.model_dump_json(), encoding="utf-8")
    monkeypatch.setenv("LIFE_OS_DATA_DIR", str(db.parent))
    monkeypatch.setattr(api, "NotionClient", lambda token: fake)
    monkeypatch.setattr(sys, "argv", ["life-os", "--json", "notion", "pull", "--config", str(path), "--dry-run"])
    assert cli.main() == 0 and json.loads(capsys.readouterr().out)["result"]["dry_run"]
    assert state(page) == api.STAGED and not records(db, "activity")
    monkeypatch.setattr(sys, "argv", ["life-os", "--json", "notion", "sync", "--config", str(path)])
    assert cli.main() == 0 and json.loads(capsys.readouterr().out)["result"]["complete"]
    assert state(page) == api.IMPORTED


def test_unapproved_inbox_fails_before_remote_access(world):
    _, _, _, adapter, fake = world
    adapter.config.live_enabled = False
    with pytest.raises(ContractError, match="approved Notion Inbox"):
        adapter.import_staged_changes(dry_run=True)
    assert not fake.calls


def test_missing_database_leaves_staged_row_retryable(world):
    db, _, _, adapter, fake = world
    adapter.path = db.with_name("missing.sqlite3")
    page = fake.stage()
    report = adapter.sync()
    assert report["pull"]["error"]["code"] == "NOT_FOUND" and report["push"] is None
    assert state(page) == api.STAGED and not adapter.path.exists() and not fake.writes()


def test_http_query_filters_are_separate(monkeypatch):
    client = api.NotionClient("synthetic")
    monkeypatch.setattr(client, "request", lambda method, path, body: (method, path, body))
    destination = str(uuid4())
    sid = "inbox:" + str(uuid4())
    assert client.query(destination, staged=True)[2] == {
        "page_size": 100, "filter": {"property": "status", "select": {"equals": api.STAGED}},
    }
    assert client.query(destination, source_id=sid, cursor="next")[2] == {
        "page_size": 100, "filter": {"property": "source_id", "rich_text": {"equals": sid}},
        "start_cursor": "next",
    }


def test_human_readable_inbox_title_and_status_icons(world):
    db, _, _, adapter, fake = world
    ok_page = fake.stage(title="英语听力打卡 · 完成", completion_status="complete")
    part_page = fake.stage(title="日常活动 · 部分", completion_status="partial")
    bad_page = fake.stage(title="无效确认示例", evidence_status="confirmed")
    result = adapter.import_staged_changes()
    assert result["complete"]
    assert state(ok_page) == api.IMPORTED and ok_page["icon"] == {"type": "emoji", "emoji": "✅"}
    assert state(part_page) == api.IMPORTED and part_page["icon"] == {"type": "emoji", "emoji": "✅"}
    assert state(bad_page) == api.REVIEW and bad_page["icon"] == {"type": "emoji", "emoji": "⚠️"}
    stored = records(db, "activity")
    assert len(stored) == 2
    assert {r["completion_status"] for r in stored} == {"complete", "partial"}
    assert "英语听力打卡" not in json.dumps(stored, ensure_ascii=False)
    # Changing title after unconfirmed ack still matches the exact same canonical receipt on replay.
    replay_page = fake.stage(title="初版标题")
    fake.fail_update = value(replay_page, "source_id")
    assert not adapter.import_staged_changes()["complete"]
    fake.fail_update = None
    fake.apply(replay_page, {"title": {"title": [{"type": "text", "text": {"content": "改过的展示标题"}}]}})
    assert adapter.import_staged_changes()["complete"]
    assert state(replay_page) == api.IMPORTED and len(records(db, "activity")) == 3


def test_notion_prompt_is_sanitized_and_filters_sensitive_routes(world, tmp_path, monkeypatch, capsys):
    db, parent, module, adapter, _ = world
    sensitive_root = mutate(db, "create", name="Synthetic sensitive root", parent_id=None)["id"]
    sensitive_leaf = mutate(db, "create", name="Synthetic sensitive leaf", parent_id=sensitive_root)["id"]
    event = adapter.config.inbox.routes["synthetic"].event_type_id
    adapter.config.scope.sensitive_branch_ids.append(sensitive_root)
    adapter.config.inbox.routes["synthetic"].label = "合成主线"
    adapter.config.inbox.routes["disabled_route"] = adapter.config.inbox.routes["synthetic"].model_copy(
        update={"enabled": False, "label": "已停用方向"})
    adapter.config.inbox.routes["secret_route"] = adapter.config.inbox.routes["synthetic"].model_copy(
        update={"module_id": sensitive_leaf, "label": "敏感子分支"})
    advice_id = str(uuid4())
    widget_state_id = str(uuid4())
    adapter.config = adapter.config.model_copy(update={
        "destination": adapter.config.destination.model_copy(update={
            "advice_data_source_id": advice_id, "widget_state_page_id": widget_state_id,
        }),
    })
    cfg_path = tmp_path / "notion.local.json"
    cfg_path.write_text(adapter.config.model_dump_json(), encoding="utf-8")
    monkeypatch.setenv("LIFE_OS_DATA_DIR", str(db.parent))

    monkeypatch.setattr(sys, "argv", ["life-os", "notion", "prompt", "--config", str(cfg_path), "--enable-writes"])
    assert cli.main() == 0
    text_out = capsys.readouterr().out
    assert adapter.config.inbox.data_source_id in text_out
    assert adapter.config.destination.summary_data_source_id in text_out
    assert advice_id in text_out and widget_state_id in text_out
    assert "DAILYTRACK_WIDGET_SNAPSHOT_V1" in text_out and "modules[].days" in text_out
    for field, notion_type in (("title", "title"), ("target_date", "rich_text"),
                               ("bullets", "rich_text"), ("generated_at", "date")):
        assert f"{field}（{notion_type}）" in text_out
    assert "date:generated_at:start" in text_out and "date:generated_at:is_datetime=1" in text_out
    assert f"统计时区 {adapter.config.scope.timezone}" in text_out
    assert "页面正文留空" in text_out and "真实换行" in text_out and "未核实" in text_out
    assert "回复与建议跟随用户语言" in text_out
    assert "synthetic" in text_out and "合成主线" in text_out
    assert "reported" in text_out and "partial" in text_out
    assert "摘要暂不可用" in text_out
    for forbidden in (parent, module, sensitive_root, sensitive_leaf, event, "disabled_route", "secret_route", "敏感子分支"):
        assert forbidden not in text_out

    monkeypatch.setattr(sys, "argv", ["life-os", "--json", "notion", "prompt", "--config", str(cfg_path),
                                       "--enable-writes"])
    assert cli.main() == 0
    payload = json.loads(capsys.readouterr().out)["result"]
    assert [r["route_key"] for r in payload["routes"]] == ["synthetic"]
    assert payload["routes"][0]["alias"] == "合成主线"

    without_advice = adapter.config.model_copy(update={
        "destination": adapter.config.destination.model_copy(update={"advice_data_source_id": None}),
    })
    cfg_path.write_text(without_advice.model_dump_json(), encoding="utf-8")
    assert cli.main() == 0
    payload = json.loads(capsys.readouterr().out)["result"]
    assert payload["advice_data_source_id"] is None
    assert advice_id not in payload["prompt"] and widget_state_id in payload["prompt"]
    assert "route_map" in payload["prompt"]
    assert "module.promote" not in payload["prompt"]
    assert "授权后的 Advice 发布" not in payload["prompt"]


def test_notion_prompt_outputs_a_new_utf8_file(world, tmp_path, monkeypatch, capsys):
    db, _, _, adapter, _ = world
    cfg_path = tmp_path / "notion.local.json"
    cfg_path.write_text(adapter.config.model_dump_json(), encoding="utf-8")
    monkeypatch.setenv("LIFE_OS_DATA_DIR", str(db.parent))
    args = ["life-os", "--json", "notion", "prompt", "--config", str(cfg_path)]
    monkeypatch.setattr(sys, "argv", args)
    assert cli.main() == 0
    expected = json.loads(capsys.readouterr().out)["result"]["prompt"].encode("utf-8")

    output = tmp_path / "DailyTrack 提示词.md"
    monkeypatch.setattr(sys, "argv", args + ["--output", str(output)])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["result"] == {"destination": str(output)}
    assert output.read_bytes() == expected

    assert cli.main() == 3
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "CONFLICT"
    assert output.read_bytes() == expected

    missing_parent = tmp_path / "missing" / "prompt.md"
    monkeypatch.setattr(sys, "argv", args + ["--output", str(missing_parent)])
    assert cli.main() == 3
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "NOT_FOUND"
    assert not missing_parent.parent.exists()


@pytest.fixture
def promotion_world(world, tmp_path):
    db, _, module, original, _ = world
    config = original.config
    config.inbox.auto_promote = True
    training = config.inbox.routes.pop("synthetic")
    configured = mutate(db, "configure", module_id=module, config={"event_types": [
        {"id": training.event_type_id, "name": "Synthetic event",
         "fields": [{"name": "note", "value_type": "text", "required": False}]}
    ]})
    training.definition_revision = configured["revision"]
    config.inbox.routes["training"] = training
    config.destination.widget_state_page_id = str(uuid4())
    fake = FakeInboxNotion(config)
    config_path = tmp_path / "notion.local.json"
    config_path.write_text(config.model_dump_json(), encoding="utf-8")
    adapter = notion.Adapter(db, config, client=fake, state_path=original.state_path, config_path=config_path)
    return db, module, adapter, fake


def widget_snapshot(adapter, fake):
    block, = fake.blocks[adapter.config.destination.widget_state_page_id]
    return json.loads("".join(part["text"]["content"] for part in block["code"]["rich_text"]))


def test_root_promotion_copies_all_history_before_removing_old_revisions(promotion_world, tmp_path, monkeypatch):
    db, training, adapter, fake = promotion_world
    first = fake.stage(route_key="training", completion_status="partial", evidence_status="confirmed",
                       confirmed_at=ISSUED)
    second = fake.stage(route_key="training", occurred_at="2026-11-21T05:20:00.123-03:30",
                        occurrence_basis="reported", completion_status="incomplete")
    assert adapter.import_staged_changes()["complete"]
    originals = {r["command_id"]: r for r in records(db, "activity")}
    first_cmd = value(first, "command_id")
    amended = submit(db, correct(originals[first_cmd], "activity", source_timezone="Asia/Shanghai",
                                 completion_status="complete", fields={"note": "Synthetic correction"}))["result"]
    originals[first_cmd] = amended
    before = adapter.export_projection(adapter.config.scope)
    ids = [value(page, "source_id") for page in (first, second)]
    page = fake.stage_promotion(migrate_source_ids=f" {ids[0]},\n{ids[1]} {ids[0]} ")
    with closing(storage.connect(db)) as conn:
        conn.execute("""CREATE TRIGGER copies_before_delete BEFORE DELETE ON activity_revisions
            WHEN (SELECT COUNT(*) FROM activity_revisions a JOIN receipts r
                  ON json_extract(a.record, '$.command_id') = r.command_id
                  WHERE a.module_id <> OLD.module_id) <> 2
            BEGIN SELECT RAISE(ABORT, 'missing backfill copies'); END""")
    replace_file = notion.os.replace
    replacements = []

    def track_replace(source, target):
        if target == adapter.config_path:
            assert source != target and source.parent == target.parent
            replacements.append(source)
        replace_file(source, target)

    monkeypatch.setattr(notion.os, "replace", track_replace)
    result = adapter.sync()
    assert result["complete"], result
    assert state(page) == api.IMPORTED and value(page, "imported_at") == FIRST_IMPORT
    assert len(replacements) == 1 and not replacements[0].exists()
    saved = projection.Config.model_validate_json(adapter.config_path.read_text(encoding="utf-8"))
    assert saved == adapter.config
    sid = value(page, "source_id")
    route = saved.inbox.routes["walking"]
    new_id = route.module_id
    assert new_id in saved.scope.summary_module_ids
    assert route.event_type_id == notion_inbox.deterministic_uuid4(f"{sid}:event_type")
    assert saved.scope.directory[new_id].source_id == "module:" + notion_inbox.deterministic_uuid4(f"{sid}:directory")
    assert route.confirmer_alias == "Synthetic confirmer"
    with closing(storage.connect(db, readonly=True)) as conn:
        assert service.read_modules(conn)[new_id]["parent_id"] is None
        assert conn.execute("PRAGMA foreign_key_check").fetchone() is None
        command_ids = {r[0] for r in conn.execute("SELECT command_id FROM receipts")}
        assert not command_ids & {first_cmd, value(second, "command_id"), amended["command_id"]}
        assert notion_inbox.deterministic_uuid4(f"{sid}:configure") in command_ids
    migrated = {r["command_id"]: r for r in records(db, "activity", history=True)}
    assert len(migrated) == 2
    for old_page in (first, second):
        old_sid = value(old_page, "source_id")
        original = originals[value(old_page, "command_id")]
        new = migrated[notion_inbox.deterministic_uuid4(f"{sid}:migrate:{old_sid}")]
        assert new["module_id"] == new_id and new["revision"] == 1
        assert new["event_id"] != original["event_id"]
        for field in ("occurred_at", "occurred_offset", "completion_status", "evidence_status",
                      "confirmation", "source_timezone", "fields", "verification"):
            assert new[field] == original[field]
        suffix = ":date_convention" if old_page is first else ""
        assert new["provenance"]["source_ref"] == old_sid + suffix
        assert value(old_page, "route_key") == "walking" and state(old_page) == api.IMPORTED
    after = adapter.export_projection(saved.scope)
    counters = lambda rows: [{k: v for k, v in row.items() if k.endswith("_count")} for row in rows]
    assert counters(before.preview()[projection.SUMMARY]) == counters(after.preview()[projection.SUMMARY])
    assert after.daily_preview() == before.daily_preview()
    matrix = widget_snapshot(adapter, fake)
    assert matrix["route_map"] == {"training": "Synthetic alias", "walking": "Walking"}
    walking = next(m for m in matrix["modules"] if m["route_key"] == "walking")
    assert (walking["depth"], walking["since"], walking["days"]) == (
        0, "2026-11-21", {"2026-11-21": "i", "2026-11-22": "c"})
    assert all(mid not in json.dumps(matrix) for mid in (training, new_id))
    exported = tmp_path / "promotion.jsonl"
    assert exchange.export_bundle(db, exported)["status"] == "ok"
    assert json.loads(exported.read_text(encoding="utf-8").splitlines()[0])["manifest"]["format_version"] == 1


def test_submodule_promotion_publishes_parent_relation_and_rollup(promotion_world):
    db, career, adapter, fake = promotion_world
    route = adapter.config.inbox.routes.pop("training")
    route.confirmer_alias = "Parent confirmer"
    route.label = "Career"
    adapter.config.inbox.routes["career"] = route
    old = fake.stage(route_key="career", completion_status="partial")
    page = fake.stage_promotion(title="Personal Projects", route_key="personal_projects",
                                parent_route_key="career", migrate_source_ids=value(old, "source_id"))
    result = adapter.sync()
    assert result["complete"] and state(page) == api.IMPORTED
    child = adapter.config.inbox.routes["personal_projects"]
    with closing(storage.connect(db, readonly=True)) as conn:
        assert service.read_modules(conn)[child.module_id]["parent_id"] == career
    assert child.confirmer_alias == "Parent confirmer"
    assert value(old, "route_key") == "personal_projects"
    rows = {api.row_source(props): (pid, api.decode(projection.MODULES, props))
            for pid, props in api.pages(fake, fake.destination.modules_data_source_id)}
    career_sid = adapter.config.scope.directory[career].source_id
    child_sid = adapter.config.scope.directory[child.module_id].source_id
    assert rows[child_sid][1]["parent"] == [rows[career_sid][0]]
    assert rows[child_sid][1]["parent_source_id"] == career_sid
    modules = {m["route_key"]: m for m in widget_snapshot(adapter, fake)["modules"]}
    assert modules["career"]["days"] == modules["personal_projects"]["days"] == {"2026-11-22": "p"}
    assert modules["personal_projects"]["depth"] == 1


@pytest.mark.parametrize("parent_key", [None, "training"])
def test_empty_promotion_then_activity_in_same_cli_sync(promotion_world, parent_key, monkeypatch, capsys):
    db, _, adapter, fake = promotion_world
    config = adapter.config
    config.inbox.confirmer_alias = "Configured confirmer"
    adapter.config_path.write_text(config.model_dump_json(), encoding="utf-8")
    later = fake.stage(route_key="walking", issued_at="2026-11-23T04:01:00Z", evidence_status="confirmed",
                       confirmed_at="2026-11-23T04:01:00Z")
    page = fake.stage_promotion(parent_route_key=parent_key, migrate_source_ids=" \t")
    monkeypatch.setenv("LIFE_OS_DATA_DIR", str(db.parent))
    monkeypatch.setenv("NOTION_TOKEN", "synthetic")
    monkeypatch.setattr(api, "NotionClient", lambda token: fake)
    monkeypatch.setattr(sys, "argv", ["life-os", "--json", "notion", "sync", "--config", str(adapter.config_path)])
    assert cli.main() == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert [r["page_id"] for r in result["pull"]["rows"]] == [page["id"], later["id"]]
    assert state(page) == state(later) == api.IMPORTED
    saved = projection.Config.model_validate_json(adapter.config_path.read_text(encoding="utf-8"))
    fact, = records(db, "activity")
    assert fact["module_id"] == saved.inbox.routes["walking"].module_id
    assert fact["confirmation"]["actor"] == "Configured confirmer"


@pytest.mark.parametrize("failure", ["bad_copy", "delete", "receipt_delete"])
def test_promotion_rolls_back_all_sqlite_changes_on_failure(promotion_world, failure):
    db, _, adapter, fake = promotion_world
    old = fake.stage(route_key="training")
    assert adapter.import_staged_changes()["complete"]
    first, = records(db, "activity")
    submit(db, correct(first, "activity", completion_status="partial"))
    with closing(storage.connect(db)) as conn:
        if failure == "bad_copy":
            conn.execute("""CREATE TRIGGER corrupt_copy AFTER INSERT ON activity_revisions
                BEGIN UPDATE activity_revisions SET record = json_set(record, '$.completion_status', 'complete')
                WHERE event_id = NEW.event_id; END""")
        elif failure == "delete":
            conn.execute("""CREATE TRIGGER block_old_revision BEFORE DELETE ON activity_revisions
                WHEN OLD.revision = 1 BEGIN SELECT RAISE(ABORT, 'delete interrupted'); END""")
        else:
            conn.execute("""CREATE TRIGGER keep_old_receipt BEFORE DELETE ON receipts
                BEGIN SELECT RAISE(IGNORE); END""")
    page = fake.stage_promotion(migrate_source_ids=value(old, "source_id"))
    before, saved = snapshot(db), adapter.config_path.read_bytes()
    fake.calls.clear()
    result = adapter.sync()
    assert result["pull"]["error"]["code"] == "STORAGE_ERROR" and result["push"] is None
    assert snapshot(db) == before and adapter.config_path.read_bytes() == saved
    assert state(page) == api.STAGED and value(old, "route_key") == "training" and not fake.writes()


@pytest.mark.parametrize("interruption", ["save", "retarget", "ack", "changed_replay"])
def test_committed_promotion_recovers_after_interruption(promotion_world, monkeypatch, interruption):
    db, _, adapter, fake = promotion_world
    old = fake.stage(route_key="training")
    assert adapter.import_staged_changes()["complete"]
    page = fake.stage_promotion(migrate_source_ids=value(old, "source_id"))
    if interruption == "save":
        replace_file = notion.os.replace
        def fail_once(source, target):
            if target == adapter.config_path:
                monkeypatch.setattr(notion.os, "replace", replace_file)
                raise OSError("synthetic save failure")
            replace_file(source, target)
        monkeypatch.setattr(notion.os, "replace", fail_once)
    else:
        fake.fail_update = value(old if interruption == "retarget" else page, "source_id")
    failed = adapter.sync()
    assert failed["push"] is None and not failed["pull"]["complete"]
    assert state(page) == api.STAGED and len(records(db, "activity")) == 1
    if interruption == "save":
        assert failed["pull"]["error"]["code"] == "NOTION_CONFIG"
        assert "walking" not in adapter.config.inbox.routes
    # Restart from disk, including when the previous run failed to save the config.
    before = snapshot(db)
    saved = projection.Config.model_validate_json(adapter.config_path.read_text(encoding="utf-8"))
    restarted = notion.Adapter(db, saved, client=fake, state_path=adapter.state_path, config_path=adapter.config_path)
    monkeypatch.setattr(service, "now", lambda: "2026-11-24T08:12:34Z")
    fake.fail_update = None
    if interruption == "changed_replay":
        fake.apply(page, api.encode_properties({"title": "Changed"}, api.PROPERTIES[api.INBOX]))
    result = restarted.import_staged_changes()
    assert result["complete"] and snapshot(db) == before
    if interruption == "changed_replay":
        assert value(page, "error_code") == "conflict"
    else:
        assert state(page) == api.IMPORTED and value(page, "imported_at") == FIRST_IMPORT
        assert value(old, "route_key") == "walking"
        migrated, = records(db, "activity")
        assert restarted.config.inbox.routes["walking"].module_id == migrated["module_id"]


def test_promotion_ack_applied_with_lost_response_is_safe_to_sync_again(promotion_world):
    db, _, adapter, fake = promotion_world
    page = fake.stage_promotion()
    fake.lose_ack_response = True
    result = adapter.sync()
    assert result["push"] is None and result["pull"]["error"]["code"] == "NOTION_RESPONSE"
    assert state(page) == api.IMPORTED and value(page, "imported_at") == FIRST_IMPORT
    before = snapshot(db)
    result = adapter.sync()
    assert result["complete"] and result["pull"]["rows"] == [] and snapshot(db) == before
    assert widget_snapshot(adapter, fake)["route_map"]["walking"] == "Walking"


def test_promotion_is_opt_in(world):
    db, _, _, adapter, fake = world
    api.upgrade_inbox_schema(fake, fake.inbox)
    page = fake.stage_promotion()
    activity = fake.stage()
    before = len(service.list_modules(db)["result"])
    assert adapter.import_staged_changes()["complete"]
    assert state(activity) == api.IMPORTED
    assert state(page) == api.REVIEW and value(page, "error_code") == "local_rejected"
    assert len(service.list_modules(db)["result"]) == before


def test_first_route_can_be_promoted_with_summary_paused(promotion_world):
    _, _, adapter, fake = promotion_world
    adapter.config.scope.summary_approved = False
    previous = adapter.config.scope.summary_module_ids.copy()
    adapter.config.inbox.routes.clear()
    page = fake.stage_promotion()
    assert adapter.sync()["complete"] and state(page) == api.IMPORTED
    assert adapter.config.inbox.routes["walking"].confirmer_alias == "本人确认"
    assert adapter.config.scope.summary_module_ids == previous
    assert widget_snapshot(adapter, fake)["route_map"] == {"walking": "Walking"}


@pytest.mark.parametrize("overrides", [
    {"evidence_status": "unverified"}, {"confirmed_at": None}, {"confirmed_at": "2026-11-23T04:00:01Z"},
    {"title": " \t "}, {"title": "walking\nnotes"}, {"title": "x" * 61}, {"schema_version": 2},
    {"occurred_at": ISSUED}, {"occurrence_basis": "date_convention"}, {"completion_status": "complete"},
    {"error_code": "conflict"}, {"route_key": "Not A Route"}, {"parent_route_key": "Not A Route"},
    {"migrate_source_ids": "inbox:bad"}, {"migrate_source_ids": "self"},
    {"migrate_source_ids": " ".join(f"inbox:00000000-0000-4000-8000-{i:012d}" for i in range(101))},
])
def test_invalid_promotion_row_is_rejected(promotion_world, overrides):
    db, _, adapter, fake = promotion_world
    sid = "inbox:" + str(uuid4())
    if overrides.get("migrate_source_ids") == "self":
        overrides = {"migrate_source_ids": sid}
    page = fake.stage_promotion(sid, **overrides)
    before = snapshot(db)
    assert adapter.import_staged_changes()["complete"]
    assert state(page) == api.REVIEW and value(page, "error_code") == "invalid_row"
    assert snapshot(db) == before


@pytest.mark.parametrize(("guard", "error"), [
    ("sensitive_parent", "route_unavailable"), ("sensitive_history", "route_unavailable"),
    ("disabled_parent", "route_unavailable"), ("archived_parent", "route_unavailable"),
    ("unmapped_parent", "route_unavailable"), ("linked_metric", "local_rejected"),
    ("unknown_activity", "local_rejected"), ("existing_route", "conflict"),
])
def test_promotion_admission_guardrails(promotion_world, guard, error):
    db, module, adapter, fake = promotion_world
    old = fake.stage(route_key="training")
    assert adapter.import_staged_changes()["complete"]
    route = adapter.config.inbox.routes["training"]
    event, = records(db, "activity")
    options = {"migrate_source_ids": value(old, "source_id")}
    if guard == "linked_metric":
        metric_id = str(uuid4())
        configured = mutate(db, "configure", module_id=module, config={"metrics": [{
            "id": metric_id, "name": "Synthetic metric", "value_type": "number", "unit": None, "aggregation": "none",
        }]})
        submit(db, envelope("metric.record", {
            "module_id": module, "metric_id": metric_id, "definition_revision": configured["revision"],
            "event_id": event["event_id"], "event_revision": 1, "value": 1, "unit": None,
            "evidence_status": "unknown", "occurred_at": None,
        }))
    elif guard == "sensitive_history":
        adapter.config.scope.sensitive_history_ids.append(module)
    elif guard == "unknown_activity":
        options["migrate_source_ids"] = "inbox:" + str(uuid4())
    elif guard == "existing_route":
        options["route_key"] = "training"
    else:
        options["parent_route_key"] = "training" if guard != "unmapped_parent" else "missing"
        options["migrate_source_ids"] = None
        if guard == "sensitive_parent":
            adapter.config.scope.sensitive_branch_ids.append(module)
        elif guard == "disabled_parent":
            route.enabled = False
        elif guard == "archived_parent":
            mutate(db, "archive", module_id=module)
    page = fake.stage_promotion(**options)
    before, saved = snapshot(db), adapter.config_path.read_bytes()
    assert adapter.import_staged_changes()["complete"]
    assert state(page) == api.REVIEW and value(page, "error_code") == error
    assert snapshot(db) == before and adapter.config_path.read_bytes() == saved
    assert value(old, "route_key") == "training"


def test_promotion_dry_run_is_read_only(promotion_world):
    db, _, adapter, fake = promotion_world
    old = fake.stage(route_key="training")
    assert adapter.import_staged_changes()["complete"]
    sid = value(old, "source_id")
    page = fake.stage_promotion(parent_route_key="training", migrate_source_ids=f"{sid},\n{sid}")
    before = db.read_bytes(), adapter.config_path.read_bytes(), deepcopy(fake.tables), adapter.config.model_dump()
    fake.calls.clear()
    result = adapter.import_staged_changes(dry_run=True)
    assert result["complete"] and result["rows"] == [{
        "page_id": page["id"], "source_id": value(page, "source_id"), "status": "would_promote",
        "route_key": "walking", "parent_route_key": "training", "migrate_count": 1,
    }]
    assert not fake.writes() and not adapter.state_path.exists()
    assert (db.read_bytes(), adapter.config_path.read_bytes(), fake.tables, adapter.config.model_dump()) == before


def test_upgrade_inbox_cli_preserves_options_and_confirms_readback(world, tmp_path, monkeypatch, capsys):
    db, _, _, adapter, fake = world
    cfg = tmp_path / "notion.local.json"
    cfg.write_text(adapter.config.model_dump_json(), encoding="utf-8")
    original = deepcopy(fake.inbox_schema)
    monkeypatch.setenv("LIFE_OS_DATA_DIR", str(db.parent))
    monkeypatch.setattr(sys, "argv", ["life-os", "--json", "notion", "upgrade-inbox", "--config", str(cfg)])
    monkeypatch.delenv("NOTION_TOKEN", raising=False)
    assert cli.main() == 2 and not fake.calls
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "VALIDATION_ERROR"
    monkeypatch.setenv("NOTION_TOKEN", "synthetic")
    monkeypatch.setattr(api, "NotionClient", lambda token: fake)
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["result"]["inbox_data_source_id"] == fake.inbox
    assert [call[0] for call in fake.calls] == ["schema", "update_data_source", "schema"]
    upgrade = fake.calls[1][2]
    assert upgrade["command_type"]["select"]["options"] == [
        *original["command_type"]["select"]["options"], {"name": api.PROMOTE_COMMAND},
    ]
    assert upgrade["parent_route_key"] == upgrade["migrate_source_ids"] == {"rich_text": {}}
    assert all(fake.inbox_schema[key] == original[key] for key in original if key != "command_type")
    assert not projection.Config.model_validate_json(cfg.read_text(encoding="utf-8")).inbox.auto_promote
    fake.calls.clear()
    assert cli.main() == 0
    assert [call[0] for call in fake.calls] == ["schema", "schema"]


def test_enabled_promotion_requires_upgraded_inbox_schema(promotion_world):
    _, _, adapter, fake = promotion_world
    fake.inbox_schema.pop("migrate_source_ids")
    unfinished = adapter.import_staged_changes()
    assert not unfinished["complete"] and unfinished["error"]["code"] == "NOTION_SCHEMA"
    assert [call[0] for call in fake.calls] == ["schema"]


def test_upgrade_inbox_fails_if_schema_patch_is_not_reflected(world, monkeypatch):
    _, _, _, _, fake = world
    monkeypatch.setattr(fake, "update_data_source", lambda *_: None)
    with pytest.raises(api.NotionError) as raised:
        api.upgrade_inbox_schema(fake, fake.inbox)
    assert raised.value.code == "NOTION_SCHEMA"


def test_prompt_includes_opt_in_promotion_and_next_day_advice(promotion_world):
    db, local_module, adapter, _ = promotion_world
    config = adapter.config
    config.inbox.fallback_route = "training"
    config.destination.advice_data_source_id = str(uuid4())
    prompt = notion.notion_dashboard.build_prompt(db, config, enable_writes=True)["prompt"]
    for expected in ("route_map", "modules[]", "[主题]", "当前兜底 training", "细项已覆盖时省略总项",
                     "module.promote", "parent_route_key", "只建模块时 migrate_source_ids 留空",
                     "evidence_status = confirmed", "issued_at 必须严格晚于提升命令", "单独确认是否迁移历史",
                     "同批暂存例外", "逐行验收两条命令", "结束复盘均不自动发布", "1–5 条脱敏可执行动作",
                     "原回执日期次日", "核对父数据源和四个字段"):
        assert expected in prompt
    assert local_module not in prompt and config.inbox.routes["training"].event_type_id not in prompt


@pytest.mark.parametrize(("template", "requirements"), [
    ("project", ("项目记录入口", "Dot 接手先查已有结果", "结束复盘均不自动发布")),
    ("morning", ("晨间行动卡", "精确查询 Advice.target_date", "字段完整、无冲突",
                 "原版晨卡", "跨日标记旧摘要", "授权 Inbox 读近期 activity.record", "07:45")),
    ("evening", ("晚间表单与提交", "短码表", "方向可多选，总状态只选一次",
                 "主观剩余精力", "锁定原回执日期", "21:30", "回显收到的日期")),
    ("friday", ("上周五 00:00（含）至本周五 00:00（不含）", "以 occurred_at 的偏移换算",
                  "分页到结束", "缺反馈记未知", "分母不可靠", "无额外提醒")),
])
def test_workflow_templates_are_read_only_by_default(world, template, requirements):
    db, _, _, adapter, fake = world
    config = adapter.config
    config.workflow = projection.WorkflowSettings(
        morning_at="07:45", evening_at="21:30", main_routes={"development": "synthetic"})
    config.inbox.routes["synthetic"].label = "合成方向"
    before = db.read_bytes()
    prompt = notion.notion_dashboard.build_prompt(db, config, template=template)["prompt"]
    assert "dailytrack-notion-workflow/v1" in prompt and "模式：只读／预演" in prompt
    assert "合成方向（synthetic）" in prompt
    assert all(item in prompt for item in requirements)
    assert "授权后的 Inbox 写入" not in prompt and "授权后的 Advice 发布" not in prompt
    assert "status = 待入库" not in prompt and db.read_bytes() == before and not fake.calls
    unverified_routes = notion.notion_dashboard.build_prompt(db.with_name("missing.sqlite3"), config, template=template)
    assert unverified_routes["routes"] == [] and "合成方向" not in unverified_routes["prompt"]


def test_evening_write_submission_is_standalone(world, tmp_path, monkeypatch, capsys):
    db, _, _, adapter, fake = world
    config = adapter.config
    config.destination.advice_data_source_id = str(uuid4())
    config_path = tmp_path / "synthetic.json"
    config_path.write_text(config.model_dump_json(), encoding="utf-8")
    monkeypatch.setenv("LIFE_OS_DATA_DIR", str(db.parent))
    monkeypatch.setattr(api, "NotionClient", lambda *_: pytest.fail("prompt generation must stay local"))
    args = ["life-os", "--json", "notion", "prompt", "--config", str(config_path)]
    monkeypatch.setattr(sys, "argv", args + ["--template", "evening", "--enable-writes"])
    assert cli.main() == 0
    prompt = json.loads(capsys.readouterr().out)["result"]["prompt"]
    for item in ("提交并同步到看板", "我授权将以下回执同步", "即使下一轮未继承任务配置",
                 "原回执日期：<YYYY-MM-DD>", "实际填写：<只填已填写项>", config.scope.timezone,
                 config.inbox.data_source_id, config.destination.advice_data_source_id,
                 "parent.data_source_id", "业务字段放在 properties",
                 "分页核对待入库和已入库", "保持 source_id 和 issued_at", "分开回报活动和建议结果",
                 "跨午夜仍沿用原日期", "空白不造活动，跳过保留原义", "partial", "一个失败不抹掉另一个",
                 "工具缺失、权限不足", "内容相同则复用", "唯一同日卡内容不同则更新原卡", "多条冲突停下"):
        assert item in prompt
    assert not fake.calls
    monkeypatch.setattr(sys, "argv", args + ["--template", "morning", "--enable-writes"])
    assert cli.main() == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "VALIDATION_ERROR"
    with pytest.raises(ContractError, match="initialized local store"):
        notion.notion_dashboard.build_prompt(tmp_path / "missing.sqlite3", config, template="evening", enable_writes=True)
    config.live_enabled = False
    with pytest.raises(ContractError, match="enabled Inbox"):
        notion.notion_dashboard.build_prompt(db, config, template="evening", enable_writes=True)


def test_sync_html_forwards_module_schedules_without_writing_display_facts(world, tmp_path):
    db, parent, module, adapter, fake = world
    adapter.config.scope.directory[module] = adapter.config.scope.directory[module].model_copy(update={
        "schedule": projection.ScheduleRule(effective_from="2026-11-16", weekdays=[1, 3, 5]),
    })
    out_html = tmp_path / "sync-sched.html"
    report = adapter.sync(as_of="2026-11-18T18:00:00+08:00", html=out_html)
    assert report["complete"] and out_html.is_file()
    raw_html = out_html.read_text(encoding="utf-8")
    payload = json.loads(raw_html.split('<script type="application/json" id="dailytrack-data">', 1)[1].split("</script>", 1)[0])
    by_id = {m["id"]: m for m in payload["modules"]}
    assert by_id[module]["schedule"] == {"effective_from": "2026-11-16", "weekdays": [1, 3, 5]}
    assert "schedule" not in by_id[parent]
