"""M10 uses temporary SQLite and simulated Notion calls throughout."""

import json
import sys
from copy import deepcopy
from dataclasses import replace
from io import BytesIO
from urllib.error import HTTPError
from uuid import uuid4

import pytest

from life_os import analytics, cli, notion, notion_api as api, projection, service, storage
from life_os.contracts import ContractError
from test_m3 import activity, confirmation, correct, definitions, mutate, submit, verification
from test_m7 import record_session, start_session

MODULES, SUMMARY = projection.MODULES, projection.SUMMARY
AS_OF = "2026-11-18T18:00:00.123999+08:00"
CUTOFF = "2026-11-18T10:00:00.000Z"
NOW = "2026-11-19T00:00:42.123Z"
SNAPSHOT = "448eb4b9-c7d2-4ab4-bb58-3b75b866c85a"
IN_WINDOW = "2026-11-18T09:20:00+08:00"
DEFINITIONS = definitions()


class FakeNotion:
    def __init__(self, destination):
        self.destination = destination
        self.tables = {destination.data_source(table): [] for table in (MODULES, SUMMARY)}
        self.pages = {}
        self.blocks = {}
        if destination.dashboard_page_id:
            self.register_dashboard(destination.dashboard_page_id)
        if destination.widget_state_page_id:
            self.register_dashboard(destination.widget_state_page_id)
        self.calls = []
        self.create_outcome = None
        self.hidden = set()
        self.fail_update = None
        self.drop_update = None
        self.fail_delete_block = None
        self.incomplete = None
        self.schema_override = None

    def register_dashboard(self, page_id, initial_blocks=()):
        self.pages[page_id] = {"object": "page", "id": page_id, "in_trash": False, "icon": None, "cover": None}
        self.blocks[page_id] = [deepcopy(item) for item in initial_blocks]

    def upload_file(self, filename, content_type, data):
        uid = str(uuid4())
        self.calls.append(("upload_file", filename, content_type, len(data)))
        return uid

    def schema(self, destination):
        self.calls.append(("schema", destination))
        table = MODULES if destination == self.destination.modules_data_source_id else SUMMARY
        props = {key: {"type": kind} for key, kind in api.PROPERTIES[table].items()}
        for key, choices in api.SELECTS[table].items():
            props[key]["select"] = {"options": [{"name": choice} for choice in choices]}
        if table == MODULES:
            props["parent"]["relation"] = {"type": "single_property", "data_source_id": destination}
        if self.schema_override and table == MODULES:
            props["parent"]["relation"].update(self.schema_override)
        return {"object": "data_source", "id": destination, "properties": props}

    def page(self, page_id):
        self.calls.append(("page", page_id))
        if page_id not in self.pages:
            raise api.NotionError("NOTION_ACCESS", "Notion returned HTTP 404", rejected=True)
        return deepcopy(self.pages[page_id])

    def query(self, destination, *, source_id=None, cursor=None):
        self.calls.append(("query", destination, source_id, cursor))
        results = [p for p in self.tables[destination] if p["id"] not in self.hidden
                   and (source_id is None or api.row_source(p["properties"]) == source_id)]
        start = int(cursor) if cursor else 0
        more = start + 1 < len(results)
        response = {"results": deepcopy(results[start:start + 1]), "has_more": more,
                    "next_cursor": str(start + 1) if more else None}
        if self.incomplete == (destination, source_id, cursor):
            response.update(request_status={"type": "incomplete"}, has_more=False, next_cursor=None)
        return response

    def add(self, destination, properties, *, icon=None):
        page = {"object": "page", "id": str(uuid4()),
                "parent": {"type": "data_source_id", "data_source_id": destination},
                "properties": {}, "icon": deepcopy(icon)}
        self.apply(page, properties)
        self.tables[destination].append(page)
        return page

    @staticmethod
    def apply(page, properties):
        for key, value in properties.items():
            kind, = value.keys()
            page["properties"][key] = {"type": kind, **deepcopy(value)}

    def create(self, destination, properties, *, icon=None):
        self.calls.append(("create", destination, deepcopy(properties)))
        outcome, self.create_outcome = self.create_outcome, None
        if outcome == "rejected":
            raise api.NotionError("NOTION_RATE_LIMIT", "synthetic body", rejected=True)
        if outcome == "lost_without_page":
            raise api.NotionError("NOTION_RESPONSE", "synthetic body")
        page = self.add(destination, properties, icon=icon)
        if outcome == "delayed":
            self.hidden.add(page["id"])
        if outcome in ("lost_with_page", "delayed"):
            raise api.NotionError("NOTION_RESPONSE", "synthetic body")

    def update(self, page_id, properties=None, *, icon=None, cover=None, clear_cover=False):
        if page_id in self.pages:
            self.calls.append(("update_page", page_id, deepcopy(icon), None if clear_cover else deepcopy(cover), clear_cover))
            if icon is not None:
                self.pages[page_id]["icon"] = deepcopy(icon)
            if clear_cover:
                self.pages[page_id]["cover"] = None
            elif cover is not None:
                self.pages[page_id]["cover"] = deepcopy(cover)
            return deepcopy(self.pages[page_id])
        page = next(p for rows in self.tables.values() for p in rows if p["id"] == page_id)
        sid = api.row_source(page["properties"])
        self.calls.append(("update", page["parent"]["data_source_id"], deepcopy(properties)))
        if sid == self.fail_update:
            raise api.NotionError("NOTION_RESPONSE", "synthetic body")
        if sid != self.drop_update:
            if properties is not None:
                self.apply(page, properties)
            if icon is not None:
                page["icon"] = deepcopy(icon)

    def block_children(self, block_id, *, cursor=None):
        self.calls.append(("block_children", block_id, cursor))
        items = [b for b in self.blocks[block_id] if not b.get("in_trash")]
        start = int(cursor) if cursor else 0
        more = start + 2 < len(items)
        return {"results": deepcopy(items[start:start + 2]), "has_more": more,
                "next_cursor": str(start + 2) if more else None}

    def append_children(self, block_id, children, *, position=None):
        self.calls.append(("append_children", block_id, deepcopy(position), len(children)))
        created = []
        for item in children:
            block = {"id": str(uuid4()), "in_trash": False, **deepcopy(item)}
            created.append(block)
        if position and position.get("type") == "start":
            self.blocks[block_id] = [*created, *self.blocks[block_id]]
            visible = [b for b in self.blocks[block_id] if not b.get("in_trash")]
            return {"results": deepcopy(visible[:100])}
        else:
            self.blocks[block_id].extend(created)
            return {"results": deepcopy(created)}

    def update_block(self, block_id, payload):
        self.calls.append(("update_block", block_id, deepcopy(payload)))
        for items in self.blocks.values():
            for block in items:
                if block["id"] == block_id:
                    if block.get("in_trash"):
                        raise api.NotionError("NOTION_HTTP", "Notion returned HTTP 400", rejected=True)
                    block.update(deepcopy(payload))
                    return deepcopy(block)
        raise api.NotionError("NOTION_ACCESS", "Notion returned HTTP 404", rejected=True)

    def create_view(self, payload):
        self.calls.append(("create_view", deepcopy(payload)))
        return {"object": "view", "id": str(uuid4()), **deepcopy(payload)}

    def delete_block(self, block_id):
        self.calls.append(("delete_block", block_id))
        if self.fail_delete_block == block_id:
            self.fail_delete_block = None
            raise api.NotionError("NOTION_RESPONSE", "synthetic delete failure")
        for items in self.blocks.values():
            for block in items:
                if block["id"] == block_id:
                    block["in_trash"] = True
                    return deepcopy(block)
        raise api.NotionError("NOTION_ACCESS", "Notion returned HTTP 404", rejected=True)

    def writes(self):
        return [call for call in self.calls
                if call[0] in ("create", "update", "update_page", "update_block", "create_view",
                               "append_children", "delete_block", "upload_file")]


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "now", lambda: NOW)
    db = tmp_path / "life-os.sqlite3"
    storage.initialize(db)
    ids = {}
    for name, parent in (("root", None), ("child", "root"), ("branch", "root"),
                         ("leaf", "branch"), ("stats", "root"), ("history", "root")):
        ids[name] = mutate(db, "create", name=f"Local synthetic {name}", parent_id=ids.get(parent))["id"]
    destination = projection.Destination(modules_data_source_id=str(uuid4()), summary_data_source_id=str(uuid4()))
    scope = projection.Scope(timezone="Asia/Shanghai", summary_approved=True,
        summary_module_ids=[ids[key] for key in ("root", "stats", "leaf", "history")],
        directory={ids[key]: {"source_id": "module:" + str(uuid4()), "alias": f"Alias {key}"}
                   for key in ("root", "child", "leaf", "history")},
        sensitive_branch_ids=[ids["branch"]], sensitive_history_ids=[ids["history"]])
    config = projection.Config(scope=scope, live_enabled=True, destination=destination)
    fake = FakeNotion(destination)
    adapter = notion.Adapter(db, config, client=fake, state_path=tmp_path / "notion.state.local.json")
    return db, ids, scope, adapter, fake


def batch(world, scope=None, **kwargs):
    db, _, default, _, _ = world
    return projection.export_projection(db, scope or default, AS_OF,
        **{"snapshot_id": SNAPSHOT, "generated_at": NOW, **kwargs})


def module_row(world, name):
    return world[2].directory[world[1][name]].source_id


def module_world(world, name):
    return world[0], None, world[1][name], deepcopy(DEFINITIONS)


def configure(world, *names):
    for name in names:
        db, _, mid, config = module_world(world, name)
        mutate(db, "configure", module_id=mid, config=config)


def test_widget_routes_share_active_scope_and_keep_legacy_projection(world, tmp_path, monkeypatch, capsys):
    db, ids, scope, adapter, fake = world
    mutate(db, "disable", module_id=ids["child"])
    mutate(db, "archive", module_id=ids["stats"])
    route = {"event_type_id": str(uuid4()), "definition_revision": 1, "enabled": True,
             "timezone": scope.timezone, "confirmer_alias": "Synthetic confirmer"}
    adapter.config.inbox = projection.InboxApproval(data_source_id=str(uuid4()), routes={
        "z_root": {**route, "module_id": ids["root"]},
        "a_root": {**route, "module_id": ids["root"], "label": "Primary"},
        "disabled_route": {**route, "module_id": ids["root"], "enabled": False},
        "disabled_module": {**route, "module_id": ids["child"]},
        "archived": {**route, "module_id": ids["stats"]},
        "sensitive": {**route, "module_id": ids["leaf"]},
        "sensitive_history": {**route, "module_id": ids["history"]},
    })
    adapter.config.destination.widget_state_page_id = str(uuid4())
    fake.register_dashboard(adapter.config.destination.widget_state_page_id)
    legacy = batch(world)
    with_routes = batch(world, inbox=adapter.config.inbox)
    assert with_routes.payload == legacy.payload and with_routes.daily_7d == legacy.daily_7d
    matrix = with_routes.matrix_preview()
    assert matrix.pop("route_map") == {"a_root": "Primary", "z_root": "Alias root"}
    modules = {mod["source_id"]: mod for mod in matrix["modules"]}
    assert modules[module_row(world, "root")]["route_key"] == "a_root"
    assert modules[module_row(world, "child")]["route_key"] is None
    assert all(mid not in with_routes.matrix_30d.decode() for mid in ids.values())
    for mod in matrix["modules"]:
        mod.pop("route_key")
    assert projection.canonical(matrix) == legacy.matrix_30d

    # An externally generated legacy batch can still be published with the current route map.
    assert adapter.upsert_projection(legacy)["complete"]
    block, = fake.blocks[adapter.config.destination.widget_state_page_id]
    widget = "".join(part["text"]["content"] for part in block["code"]["rich_text"])
    assert json.loads(widget) == with_routes.matrix_preview()
    modified = with_routes.matrix_preview()
    modified["route_map"]["unapproved"] = "Injected"
    with pytest.raises(ContractError, match="differs"):
        adapter.upsert_projection(replace(with_routes, matrix_30d=projection.canonical(modified)))

    cfg = tmp_path / "notion.local.json"
    cfg.write_text(adapter.config.model_dump_json(), encoding="utf-8")
    monkeypatch.setenv("LIFE_OS_DATA_DIR", str(db.parent))
    monkeypatch.setattr(sys, "argv", ["life-os", "--json", "notion", "push", "--config", str(cfg),
                                     "--dry-run", "--as-of", AS_OF])
    assert cli.main() == 0
    preview = json.loads(capsys.readouterr().out)["result"]
    assert preview["widget_snapshot"]["snapshot"] == with_routes.matrix_preview()


def test_exact_scope_window_evidence_parity_and_one_read_snapshot(world, monkeypatch):
    db, ids, scope, _, _ = world
    configure(world, "root", "stats", "leaf", "history", "child")
    root, stats = module_world(world, "root"), module_world(world, "stats")
    submit(db, activity(root, occurred_at=IN_WINDOW, completion_status="complete"))
    unverified = activity(root, occurred_at="2026-11-12T00:00:00+08:00", completion_status="incomplete",
                          evidence_status="unverified")
    unverified["provenance"]["source_ref"] = "synthetic:private"
    submit(db, unverified)
    confirmed = submit(db, activity(stats, occurred_at=IN_WINDOW, completion_status="unknown",
                                    evidence_status="confirmed", confirmation=confirmation()))["result"]
    submit(db, correct(confirmed, "activity", evidence_status="verified", verification=verification(2)))
    submit(db, activity(stats, occurred_at="2026-11-08T00:00:00+08:00",
                        evidence_status="confirmed", confirmation=confirmation()))
    for when in (None, "2026-11-18T18:00:00.123001+08:00", "2026-11-18T18:00:00.100+08:00"):
        submit(db, activity(root, occurred_at=when))
    for module in (root, stats):
        # 0.004 minutes each rounds to 0.01 when aggregated.
        record_session(module, [(IN_WINDOW, "2026-11-18T09:20:00.240+08:00")])
    mutate(db, "disable", module_id=ids["stats"])
    calls = []
    connect = storage.connect

    def spy(path, **kwargs):
        calls.append((path, kwargs))
        return connect(path, **kwargs)

    monkeypatch.setattr(storage, "connect", spy)
    before = db.read_bytes()
    baseline = batch(world)
    assert calls == [(db, {"readonly": True})]
    assert db.read_bytes() == before
    rows = baseline.preview()
    assert {r["title"] for r in rows[MODULES]} == {"Alias root", "Alias child"}
    assert all(set(r) == api.PROPERTIES[table].keys() for table, records in rows.items() for r in records)
    assert not any(mid.encode() in baseline.payload for mid in ids.values())
    for row in rows[SUMMARY]:
        reports = [analytics.report(db, days=row["window_days"], module_id=ids[key], as_of=CUTOFF)["result"]
                   for key in ("root", "stats")]
        assert row["as_of"] == CUTOFF
        assert row["generated_at"] == "2026-11-19T00:00:00.000Z"
        assert row["window_start"] == reports[0]["window"]["start_at"].replace("Z", ".000Z")
        acts = [r["totals"]["activities"] for r in reports]
        assert row["activity_count"] == sum(a["record_count"] for a in acts)
        for key, field in projection.COMPLETION_FIELDS.items():
            assert row[field] == sum(a["completion_counts"][key] for a in acts)
        for key, field in projection.EVIDENCE_FIELDS.items():
            assert row[field] == sum(a["coverage"]["included_evidence_counts"][key] for a in acts)
        assert row["closed_minutes"] == 0.01 and row["closed_duration_status"] == "data"
    assert [r["activity_count"] for r in rows[SUMMARY]] == [3, 4]

    for name in ("leaf", "history", "child"):
        module = module_world(world, name)
        item = submit(db, activity(module, occurred_at=IN_WINDOW))["result"]
        submit(db, correct(item, "activity", completion_status="complete"))
        record_session(module, [(IN_WINDOW, "2026-11-18T11:30:00+08:00")], title="Excluded synthetic text")
    after = batch(world)
    assert after.payload == baseline.payload and after.daily_7d == baseline.daily_7d
    assert after.matrix_30d == baseline.matrix_30d
    assert not any(mid.encode() in baseline.matrix_30d for mid in ids.values())
    matrix = baseline.matrix_preview()
    assert matrix["marker"] == "DAILYTRACK_WIDGET_SNAPSHOT_V1"
    root_matrix = next(m for m in matrix["modules"] if m["title"] == "Alias root")
    assert root_matrix["days"]["2026-11-18"] == "c"
    assert root_matrix["days"]["2026-11-12"] == "i"
    child_matrix = next(m for m in matrix["modules"] if m["title"] == "Alias child")
    assert child_matrix["days"] == {}
    days = baseline.daily_preview()
    assert len(days) == 7 and sum(d["activity_count"] for d in days) == 3
    assert sum(d["complete"] for d in days) == 1 and sum(d["incomplete_count"] for d in days) == 1


def test_empty_zero_and_sensitive_move(world):
    db, ids, scope, _, _ = world
    start_session(module_world(world, "root"), IN_WINDOW)
    assert {(r["closed_duration_status"], r["closed_minutes"]) for r in batch(world).preview()[SUMMARY]} == {
        ("no_data", None)}
    record_session(module_world(world, "root"), [(IN_WINDOW, IN_WINDOW)])
    assert {(r["closed_duration_status"], r["closed_minutes"]) for r in batch(world).preview()[SUMMARY]} == {
        ("data", 0)}
    mutate(db, "move", module_id=ids["child"], parent_id=ids["branch"])
    mutate(db, "move", module_id=ids["history"], parent_id=None)
    assert {r["title"] for r in batch(world).preview()[MODULES]} == {"Alias root"}
    invalid_zone = scope.model_copy(update={"timezone": "Invalid/Zone"})
    with pytest.raises(ContractError, match="IANA"):
        batch(world, invalid_zone)


def test_upsert_parent_order_repeat_rename_and_move(world):
    db, ids, scope, adapter, fake = world
    before = db.read_bytes()
    first = batch(world)
    assert adapter.upsert_projection(first)["complete"]
    assert db.read_bytes() == before
    summary_dst, modules_dst = fake.destination.summary_data_source_id, fake.destination.modules_data_source_id
    summary_write = next(i for i, (kind, dst, *_) in enumerate(fake.calls)
                         if kind in ("create", "update") and dst == summary_dst)
    last_module_write = max(i for i, (kind, dst, *_) in enumerate(fake.calls)
                            if kind in ("create", "update") and dst == modules_dst)
    verified = {call[2] for call in fake.calls[last_module_write + 1:summary_write] if call[:2] == ("query", modules_dst)}
    assert verified == {module_row(world, "root"), module_row(world, "child")}
    assert adapter.reconcile()["summary_scope"] == "current"
    assert adapter.reconcile()["last_successful_publish_at"] == NOW
    pages = {api.row_source(page["properties"]): page["id"] for page in fake.tables[modules_dst]}
    child = next(page for page in fake.tables[modules_dst] if page["id"] == pages[module_row(world, "child")])
    assert api.decode(MODULES, child["properties"])["parent"] == [pages[module_row(world, "root")]]
    fake.calls.clear()
    assert adapter.upsert_projection(first)["complete"]
    assert not fake.writes()

    mutate(db, "rename", module_id=ids["child"], name="Renamed private title")
    mutate(db, "move", module_id=ids["child"], parent_id=ids["stats"])
    assert adapter.upsert_projection(batch(world))["complete"]
    assert api.decode(MODULES, child["properties"])["title"] == "Alias child"
    scope.directory[ids["child"]].alias = "Approved rename"
    assert adapter.upsert_projection(batch(world))["complete"]
    child_row = api.decode(MODULES, child["properties"])
    assert child_row["title"] == "Approved rename"
    assert child_row["parent_source_id"] is None and child_row["parent"] == []
    assert {api.row_source(page["properties"]): page["id"] for page in fake.tables[modules_dst]} == pages


def test_duplicate_in_later_page_and_incomplete_lookup_prevent_writes(world):
    _, _, _, adapter, fake = world
    assert adapter.upsert_projection(batch(world))["complete"]
    dst = fake.destination.summary_data_source_id
    row = batch(world).preview()[SUMMARY][0]
    duplicate = fake.add(dst, api.encode(SUMMARY, row))
    fake.calls.clear()
    result = adapter.upsert_projection(batch(world))
    assert result["error"]["code"] == "NOTION_DUPLICATE"
    assert ("query", dst, "summary:7d", "1") in fake.calls and not fake.writes()
    audit = adapter.reconcile()
    assert audit["tables"][SUMMARY]["duplicate"] == ["summary:7d"]
    assert audit["summary_batch"] is None and audit["partial_batch"]
    fake.tables[dst].remove(duplicate)
    fake.incomplete = (dst, "summary:7d", None)
    assert adapter.upsert_projection(batch(world))["error"]["code"] == "NOTION_QUERY_INCOMPLETE"
    assert not fake.writes()


@pytest.mark.parametrize("outcome", ["lost_with_page", "delayed", "lost_without_page", "rejected"])
def test_create_uncertainty_survives_adapter_restart(world, outcome):
    db, _, _, adapter, fake = world
    fake.create_outcome = outcome
    first = adapter.upsert_projection(batch(world))
    if outcome == "lost_with_page":
        assert first["complete"] and len(fake.tables[fake.destination.modules_data_source_id]) == 2
        return
    if outcome == "rejected":
        assert first["error"]["code"] == "NOTION_RATE_LIMIT"
        assert adapter.upsert_projection(batch(world))["complete"]
        return
    assert first["error"]["code"] == "NOTION_CREATE_UNCONFIRMED"
    restarted = notion.Adapter(db, adapter.config, client=fake, state_path=adapter.state_path)
    fake.calls.clear()
    assert restarted.upsert_projection(batch(world))["error"]["code"] == "NOTION_CREATE_UNCONFIRMED"
    assert not fake.writes()
    assert restarted.reconcile()["tables"][MODULES]["unresolved_creates"] == 1
    if outcome == "delayed":
        fake.hidden.clear()
        assert restarted.upsert_projection(batch(world))["complete"]
        assert len(fake.tables[fake.destination.modules_data_source_id]) == 2
        assert restarted.reconcile()["tables"][MODULES]["unresolved_creates"] == 0


def test_module_readback_failure_and_partial_summary_preserve_last_success(world, monkeypatch):
    db, _, scope, adapter, fake = world
    fake.drop_update = module_row(world, "child")
    initial = adapter.upsert_projection(batch(world))
    assert not initial["complete"] and initial["error"]["code"] == "NOTION_READBACK"
    assert not fake.tables[fake.destination.summary_data_source_id]
    fake.drop_update = None
    assert adapter.upsert_projection(batch(world))["complete"]
    new_time = "2026-11-20T00:00:00.000Z"
    monkeypatch.setattr(service, "now", lambda: new_time)
    changed = projection.export_projection(db, scope, "2026-11-18T14:00:00+08:00",
                                           generated_at=new_time, snapshot_id=str(uuid4()))
    fake.fail_update = "summary:30d"
    failed = adapter.upsert_projection(changed)
    assert not failed["complete"] and failed["error"]["source_id"] == "summary:30d"
    writes = fake.writes()
    state_before = adapter.state_path.read_bytes()
    configure(world, "root")
    submit(db, activity(module_world(world, "root"), occurred_at=IN_WINDOW))
    audit = adapter.reconcile()
    assert audit["summary_batch"] is None and audit["partial_batch"]
    assert set(audit["tables"][SUMMARY]["differences"]) == {"summary:7d", "summary:30d"}
    assert audit["last_successful_publish_at"] == NOW
    assert fake.writes() == writes and adapter.state_path.read_bytes() == state_before
    fake.fail_update = None
    assert adapter.upsert_projection(batch(world, generated_at=new_time, snapshot_id=str(uuid4())))["complete"]
    assert adapter.reconcile()["last_successful_publish_at"] == new_time


def test_reconcile_stale_values_revocation_and_obsolete_relation(world):
    db, ids, scope, adapter, fake = world
    configure(world, "root")
    assert adapter.upsert_projection(batch(world))["complete"]
    audit = adapter.reconcile()
    assert audit["stale"] is True and not audit["partial_batch"]
    # Narrowing an empty exact module leaves values identical but changes approval.
    scope.summary_module_ids.remove(ids["stats"])
    assert adapter.reconcile()["summary_scope"] == "changed"
    submit(db, activity(module_world(world, "root"), occurred_at=IN_WINDOW, completion_status="complete"))
    deltas = adapter.reconcile()["tables"][SUMMARY]["differences"]
    assert deltas["summary:7d"] == ["activity_count", "completion_complete_count", "evidence_unknown_count"]
    scope.directory[ids["root"]].alias = None
    scope.summary_approved = False
    fake.calls.clear()
    audit = adapter.reconcile()
    assert audit["summary_scope"] == "paused" and audit["tables"][SUMMARY]["obsolete_rows"] == 2
    assert audit["tables"][MODULES]["obsolete_rows"] == 1
    assert audit["tables"][MODULES]["differences"][module_row(world, "child")] == ["parent", "parent_source_id"]
    assert not fake.writes()
    result = adapter.upsert_projection(batch(world))
    assert result["complete"] and result["summary_status"] == "paused"
    assert all(call[1] == fake.destination.modules_data_source_id for call in fake.writes())


def test_bad_schema_or_unlisted_property_is_stopped_before_write(world):
    _, _, _, adapter, fake = world
    fake.schema_override = {"type": "dual_property"}
    result = adapter.upsert_projection(batch(world))
    assert result["error"]["code"] == "NOTION_SCHEMA"
    assert not fake.writes()
    original = batch(world)
    rows = original.preview()
    rows[SUMMARY][0]["note"] = "synthetic is still out of scope"
    with pytest.raises(ContractError, match="current approved"):
        adapter.upsert_projection(replace(original, payload=projection.canonical(rows)))
    assert not fake.writes()


def test_old_batch_cannot_publish_after_module_moves_into_sensitive_branch(world):
    db, ids, _, adapter, fake = world
    old = batch(world)
    mutate(db, "move", module_id=ids["child"], parent_id=ids["branch"])
    with pytest.raises(ContractError, match="current approved"):
        adapter.upsert_projection(old)
    assert not fake.calls


def test_cli_dry_run_never_instantiates_client_and_live_is_explicit(world, tmp_path, monkeypatch, capsys):
    db, _, scope, adapter, fake = world
    monkeypatch.setenv("LIFE_OS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NOTION_TOKEN", "synthetic-unused-token")
    config_path = tmp_path / "notion.local.json"
    config_path.write_text(adapter.config.model_dump_json(), encoding="utf-8")

    def forbidden(_token):
        pytest.fail("dry-run contacted the client")

    monkeypatch.setattr(api, "NotionClient", forbidden)
    before = db.read_bytes()
    command = ["life-os", "--json", "notion", "push", "--config", str(config_path), "--as-of", AS_OF]
    monkeypatch.setattr(sys, "argv", [*command, "--dry-run"])
    assert cli.main() == 0
    preview = json.loads(capsys.readouterr().out)["result"]
    assert preview["dry_run"] and preview["records"][SUMMARY][0]["as_of"] == CUTOFF
    assert len(preview["daily_7d"]) == 7
    assert db.read_bytes() == before and not list(tmp_path.glob("*.state.local.json"))
    with_dashboard = adapter.config.model_copy(update={
        "destination": adapter.config.destination.model_copy(update={"dashboard_page_id": str(uuid4())})
    })
    config_path.write_text(with_dashboard.model_dump_json(), encoding="utf-8")
    assert cli.main() == 0
    dash_preview = json.loads(capsys.readouterr().out)["result"]
    assert dash_preview["dashboard"]["page_id"] == with_dashboard.destination.dashboard_page_id
    assert dash_preview["dashboard"]["block_count"] >= 5 and not list(tmp_path.glob("*.state.local.json"))
    config_path.write_text(projection.Config(scope=scope).model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", command)
    assert cli.main() == 4
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "NOTION_DISABLED"

    config_path.write_text(adapter.config.model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(api, "NotionClient", lambda _token: fake)
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["result"]["complete"]
    monkeypatch.setattr(sys, "argv", ["life-os", "--json", "notion", "reconcile", "--config", str(config_path)])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["result"]["summary_scope"] == "current"


def test_http_transport_shapes_and_error_redaction(monkeypatch):
    requests = []
    client = api.NotionClient("synthetic-token")
    source = str(uuid4())
    page = str(uuid4())
    properties = {"title": {"title": [{"type": "text", "text": {"content": "Synthetic"}}]}}

    def open_mock(request, *, timeout):
        assert timeout > 0
        requests.append((request.get_method(), request.full_url, request.data, dict(request.header_items())))
        if request.get_method() == "PATCH":
            raise HTTPError(request.full_url, 429, "server body with private data", {}, BytesIO(b"private"))
        return BytesIO(b"{}")

    monkeypatch.setattr(client.opener, "open", open_mock)
    monkeypatch.setattr(api, "sleep", lambda _seconds: None)
    client.schema(source)
    client.query(source, source_id="summary:7d", cursor="synthetic cursor")
    client.create(source, properties)
    with pytest.raises(api.NotionError) as error:
        client.update(page, properties)
    assert error.value.code == "NOTION_RATE_LIMIT" and error.value.rejected
    assert error.value.message == "Notion returned HTTP 429"
    root = "https://api.notion.com/v1/"
    assert [item[:2] for item in requests] == [
        ("GET", root + f"data_sources/{source}"), ("POST", root + f"data_sources/{source}/query"),
        ("POST", root + "pages"), ("PATCH", root + f"pages/{page}"),
    ]
    assert all(headers["Notion-version"] == api.API_VERSION for _, _, _, headers in requests)
    assert json.loads(requests[1][2]) == {"page_size": 100, "start_cursor": "synthetic cursor",
        "filter": {"property": "source_id", "rich_text": {"equals": "summary:7d"}}}
    assert json.loads(requests[2][2]) == {
        "parent": {"type": "data_source_id", "data_source_id": source}, "properties": properties}


def max_nesting(blocks):
    def depth(block):
        kind = block["type"]
        children = block.get(kind, {}).get("children") or []
        return 0 if not children else 1 + max(depth(child) for child in children)
    return max((depth(b) for b in blocks), default=0)


def test_dashboard_publish_modes_preserves_user_blocks_and_recovers_delete(world, tmp_path):
    db, ids, scope, _, _ = world
    configure(world, "root", "stats")
    page_id = str(uuid4())
    destination = projection.Destination(
        modules_data_source_id=str(uuid4()), summary_data_source_id=str(uuid4()), dashboard_page_id=page_id)
    config = projection.Config(scope=scope, live_enabled=True, destination=destination)
    fake = FakeNotion(destination)
    user_para = {"id": str(uuid4()), "object": "block", "type": "paragraph", "in_trash": False,
                 "paragraph": {"rich_text": []}}
    child_db = {"id": str(uuid4()), "object": "block", "type": "child_database", "in_trash": False,
                "child_database": {"title": "Inbox"}}
    fake.register_dashboard(page_id, initial_blocks=[user_para, child_db])
    adapter = notion.Adapter(db, config, client=fake, state_path=tmp_path / "dash.state.local.json")

    # 1. Activities-only mode (no closed timing) -> rhythm callout, no mermaid bar chart, T1 clears cover & uploads icon once
    submit(db, activity(module_world(world, "root"), occurred_at=IN_WINDOW, completion_status="complete"))
    first = adapter.upsert_projection(batch(world))
    assert first["complete"] and first["dashboard_status"] == "confirmed"
    assert fake.pages[page_id]["icon"]["type"] == "file_upload"
    assert fake.pages[page_id]["cover"] is None
    assert sum(1 for c in fake.calls if c[0] == "upload_file") == 1
    active = [b for b in fake.blocks[page_id] if not b.get("in_trash")]
    assert active[-2:] == [user_para, child_db]
    managed_first = active[:-2]
    assert max_nesting(managed_first) <= 2
    assert "xychart-beta" not in json.dumps(managed_first, ensure_ascii=False)
    assert "旧摘要" in json.dumps(managed_first[0], ensure_ascii=False)
    assert r"\\LARGE{\\mathbf{" in json.dumps(managed_first, ensure_ascii=False)

    # 2. Add timing -> Mermaid xychart-beta chart, and simulate mid-cleanup delete failure then recover
    record_session(module_world(world, "root"), [(IN_WINDOW, "2026-11-18T10:35:00+08:00")])
    fake.fail_delete_block = managed_first[0]["id"]
    interrupted = adapter.upsert_projection(batch(world, snapshot_id=str(uuid4())))
    assert not interrupted["complete"] and interrupted["error"]["table"] == "Dashboard"
    # Retry cleans up both previous batches and leaves exactly one fresh dashboard + untouched user blocks
    recovered = adapter.upsert_projection(batch(world, snapshot_id=str(uuid4())))
    assert recovered["complete"] and recovered["dashboard_status"] == "confirmed"
    # Branding assets are cached by hash and not re-uploaded on subsequent pushes
    assert sum(1 for c in fake.calls if c[0] == "upload_file") == 1
    active = [b for b in fake.blocks[page_id] if not b.get("in_trash")]
    assert active[-2:] == [user_para, child_db]
    managed_second = active[:-2]
    assert max_nesting(managed_second) <= 2
    dumped = json.dumps(managed_second, ensure_ascii=False)
    assert "xychart-beta" in dumped and "1 小时 15 分钟" in dumped
    assert not any(mid in dumped for mid in ids.values())

    # 3. 30-day fallback pie chart when 7d is empty while 30d has records
    later_as_of = "2026-11-28T18:00:00+08:00"
    later = projection.export_projection(db, scope, later_as_of,
                                         generated_at="2026-11-28T10:00:00.000Z", snapshot_id=str(uuid4()))
    later_rendered = notion.notion_dashboard.render_dashboard_blocks(later, now_iso="2026-11-28T10:00:00.000Z")
    later_dump = json.dumps(later_rendered["blocks"], ensure_ascii=False)
    assert later_rendered["mode"] == "overview_30d" and "pie showData" in later_dump
    assert "暂无记录" in later_dump and max_nesting(later_rendered["blocks"]) <= 2

    # 4. Paused summary still refreshes dashboard safely without losing child_database
    scope.summary_approved = False
    paused = adapter.upsert_projection(batch(world, scope=scope, snapshot_id=str(uuid4())))
    assert paused["complete"] and paused["summary_status"] == "paused" and paused["dashboard_status"] == "confirmed"
    active = [b for b in fake.blocks[page_id] if not b.get("in_trash")]
    assert active[-2:] == [user_para, child_db]
    assert "统计已暂停" in json.dumps(active[0], ensure_ascii=False)


def test_http_dashboard_and_icon_requests(monkeypatch):
    requests = []
    client = api.NotionClient("synthetic-token")
    page = str(uuid4())
    block = str(uuid4())
    upload_id = str(uuid4())

    def open_mock(request, *, timeout):
        requests.append((request.get_method(), request.full_url, request.data, dict(request.header_items())))
        if request.full_url.endswith("/file_uploads"):
            return BytesIO(json.dumps({"id": upload_id, "status": "pending"}).encode("utf-8"))
        if request.full_url.endswith(f"/file_uploads/{upload_id}/send"):
            return BytesIO(json.dumps({"id": upload_id, "status": "uploaded"}).encode("utf-8"))
        return BytesIO(b"{}")

    monkeypatch.setattr(client.opener, "open", open_mock)
    monkeypatch.setattr(api, "sleep", lambda _seconds: None)
    client.page(page)
    client.block_children(page, cursor="abc")
    client.append_children(page, [{"object": "block", "type": "divider", "divider": {}}], position={"type": "start"})
    client.delete_block(block)
    returned_id = client.upload_file("demo.png", "image/png", b"\x89PNG")
    assert returned_id == upload_id
    client.update(page, icon=api.file_upload_object(upload_id), cover=api.file_upload_object(upload_id))
    client.update(page, icon=api.file_upload_object(upload_id), clear_cover=True)
    client.update_block(block, {"code": {"rich_text": [], "language": "json"}})
    client.create_view({"data_source_id": page, "type": "list"})
    root = "https://api.notion.com/v1/"
    assert [(m, u) for m, u, _, _ in requests] == [
        ("GET", root + f"pages/{page}"),
        ("GET", root + f"blocks/{page}/children?page_size=100&start_cursor=abc"),
        ("PATCH", root + f"blocks/{page}/children"),
        ("DELETE", root + f"blocks/{block}"),
        ("POST", root + "file_uploads"),
        ("POST", root + f"file_uploads/{upload_id}/send"),
        ("PATCH", root + f"pages/{page}"),
        ("PATCH", root + f"pages/{page}"),
        ("PATCH", root + f"blocks/{block}"),
        ("POST", root + "views"),
    ]
    assert json.loads(requests[2][2])["position"] == {"type": "start"}
    assert b'name="file"; filename="demo.png"' in requests[5][2] and b"\x89PNG" in requests[5][2]
    assert requests[5][3]["Content-type"].startswith("multipart/form-data; boundary=")
    assert json.loads(requests[6][2]) == {
        "icon": {"type": "file_upload", "file_upload": {"id": upload_id}},
        "cover": {"type": "file_upload", "file_upload": {"id": upload_id}},
    }
    assert json.loads(requests[7][2]) == {
        "icon": {"type": "file_upload", "file_upload": {"id": upload_id}},
        "cover": None,
    }
    assert json.loads(requests[8][2]) == {"code": {"rich_text": [], "language": "json"}}
    assert json.loads(requests[9][2]) == {"data_source_id": page, "type": "list"}


def test_widget_snapshot_embed_mode_cover_opt_in_and_validation(world, tmp_path, monkeypatch, capsys):
    db, ids, scope, _, _ = world
    configure(world, "root")
    submit(db, activity(module_world(world, "root"), occurred_at=IN_WINDOW, completion_status="complete"))

    # Validation guards for widget_embed_url and distinct page IDs
    m_ds, s_ds, dash_id, state_id = str(uuid4()), str(uuid4()), str(uuid4()), str(uuid4())
    with pytest.raises(ValueError, match="https://"):
        projection.Destination(modules_data_source_id=m_ds, summary_data_source_id=s_ds,
                               widget_embed_url="http://example.com/widget")
    with pytest.raises(ValueError, match="https://"):
        projection.Destination(modules_data_source_id=m_ds, summary_data_source_id=s_ds,
                               widget_embed_url="https://example.com/has space")
    with pytest.raises(ValueError, match="distinct"):
        projection.Destination(modules_data_source_id=m_ds, summary_data_source_id=s_ds,
                               dashboard_page_id=dash_id, widget_state_page_id=dash_id)

    # Rich text chunking respects Notion's 2000-char ceiling
    long_text = "x" * 4000
    chunks = notion.notion_dashboard.chunk_rich_text(long_text)
    assert len(chunks) == 3 and all(len(c["text"]["content"]) <= 1800 for c in chunks)
    assert "".join(c["text"]["content"] for c in chunks) == long_text

    # Embed mode + widget snapshot create, in-place update, and deleted-block recovery
    embed_url = "https://widget.example.test/?k=synthetic-key"
    destination = projection.Destination(
        modules_data_source_id=m_ds, summary_data_source_id=s_ds,
        dashboard_page_id=dash_id, widget_state_page_id=state_id,
        widget_embed_url=embed_url, dashboard_cover=False,
    )
    config = projection.Config(scope=scope, live_enabled=True, destination=destination)
    fake = FakeNotion(destination)
    state_file = tmp_path / "embed.state.local.json"
    adapter = notion.Adapter(db, config, client=fake, state_path=state_file)

    first = adapter.upsert_projection(batch(world))
    assert first["complete"] and first["dashboard_status"] == "confirmed"
    dash_blocks = [b for b in fake.blocks[dash_id] if not b.get("in_trash")]
    assert [b["type"] for b in dash_blocks] == ["embed", "toggle", "divider"]
    assert dash_blocks[0]["embed"]["url"] == embed_url
    assert fake.pages[dash_id]["cover"] is None

    snap_blocks = [b for b in fake.blocks[state_id] if not b.get("in_trash")]
    assert len(snap_blocks) == 1 and snap_blocks[0]["type"] == "code"
    snap_id = snap_blocks[0]["id"]
    decoded_snap = json.loads("".join(rt["text"]["content"] for rt in snap_blocks[0]["code"]["rich_text"]))
    assert decoded_snap["marker"] == "DAILYTRACK_WIDGET_SNAPSHOT_V1"
    assert not any(mid in json.dumps(decoded_snap) for mid in ids.values())

    # Second push updates the existing snapshot block in-place (no duplicate append)
    fake.calls.clear()
    second = adapter.upsert_projection(batch(world, snapshot_id=str(uuid4())))
    assert second["complete"]
    assert ("update_block", snap_id) in [(c[0], c[1]) for c in fake.calls]
    assert not [c for c in fake.calls if c[0] == "append_children" and c[1] == state_id]

    # Deleting snapshot block in Notion triggers clean recovery on next push
    fake.delete_block(snap_id)
    third = adapter.upsert_projection(batch(world, snapshot_id=str(uuid4())))
    assert third["complete"]
    active_snaps = [b for b in fake.blocks[state_id] if not b.get("in_trash")]
    assert len(active_snaps) == 1 and active_snaps[0]["id"] != snap_id

    # Switching destination widget/cover options on the same core binding preserves local state cleanly
    upgraded_dest = destination.model_copy(update={"dashboard_cover": True})
    upgraded_adapter = notion.Adapter(db, config.model_copy(update={"destination": upgraded_dest}),
                                      client=fake, state_path=state_file)
    assert upgraded_adapter.upsert_projection(batch(world, snapshot_id=str(uuid4())))["complete"]
    assert fake.pages[dash_id]["cover"]["type"] == "file_upload"

    # Explicit dashboard_cover=True opts back into cover upload on a fresh store too
    cover_dest = destination.model_copy(update={"dashboard_cover": True})
    cover_fake = FakeNotion(cover_dest)
    cover_adapter = notion.Adapter(db, config.model_copy(update={"destination": cover_dest}),
                                   client=cover_fake, state_path=tmp_path / "cover.state.local.json")
    assert cover_adapter.upsert_projection(batch(world))["complete"]
    assert cover_fake.pages[dash_id]["cover"]["type"] == "file_upload"
    assert sum(1 for c in cover_fake.calls if c[0] == "upload_file") == 2

    # CLI push --dry-run uses embed mode and emits widget_snapshot preview without touching client
    monkeypatch.setenv("LIFE_OS_DATA_DIR", str(tmp_path))
    config_path = tmp_path / "embed.local.json"
    config_path.write_text(config.model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(api, "NotionClient", lambda _t: pytest.fail("dry-run should not call client"))
    monkeypatch.setattr(sys, "argv", ["life-os", "--json", "notion", "push", "--config", str(config_path),
                                      "--as-of", AS_OF, "--dry-run"])
    assert cli.main() == 0
    out = json.loads(capsys.readouterr().out)["result"]
    assert out["dashboard"]["mode"] == "embed"
    assert out["dashboard"]["blocks"][0]["embed"]["url"] == embed_url
    assert out["widget_snapshot"]["page_id"] == state_id
    assert out["widget_snapshot"]["snapshot"]["marker"] == "DAILYTRACK_WIDGET_SNAPSHOT_V1"


def test_partial_native_and_subtree_rollup_in_projection_and_m8(world, tmp_path):
    db, ids, scope, _, _ = world
    configure(world, "root", "child")
    # Approve child in summary_module_ids so root -> child is an approved subtree
    sub_scope = scope.model_copy(update={"summary_module_ids": [ids["root"], ids["child"]]})
    # Day 1 (2026-11-16): root complete + child incomplete -> root rolls up to 'c', child stays 'i'
    submit(db, activity(module_world(world, "root"), occurred_at="2026-11-16T22:00:00+08:00", completion_status="complete"))
    submit(db, activity(module_world(world, "child"), occurred_at="2026-11-16T22:00:00+08:00", completion_status="incomplete"))
    # Day 2 (2026-11-17): native explicit 'partial' on child -> both child and root are 'p'
    submit(db, activity(module_world(world, "child"), occurred_at="2026-11-17T22:00:00+08:00", completion_status="partial"))
    # Day 3 (2026-11-18): root complete + child unknown -> missing feedback stays unknown, root remains 'c'
    submit(db, activity(module_world(world, "root"), occurred_at=IN_WINDOW, completion_status="complete"))
    submit(db, activity(module_world(world, "child"), occurred_at=IN_WINDOW, completion_status="unknown"))

    proj = projection.export_projection(db, sub_scope, AS_OF, snapshot_id=SNAPSHOT, generated_at=NOW)
    rows = proj.preview()
    s7 = next(r for r in rows[SUMMARY] if r["source_id"] == "summary:7d")
    assert s7["completion_complete_count"] == 2
    assert s7["completion_partial_count"] == 1
    assert s7["completion_incomplete_count"] == 1
    assert s7["completion_unknown_count"] == 1
    assert s7["activity_count"] == 5

    mat = proj.matrix_preview()
    root_m = next(m for m in mat["modules"] if m["title"] == "Alias root")
    child_m = next(m for m in mat["modules"] if m["title"] == "Alias child")
    assert root_m["days"] == {"2026-11-16": "c", "2026-11-17": "p", "2026-11-18": "c"}
    assert child_m["days"] == {"2026-11-16": "i", "2026-11-17": "p", "2026-11-18": "u"}
    # Effective start date pulls back to earliest backfilled activity (2026-11-16 < created_at 2026-11-19)
    assert root_m["since"] == "2026-11-16" and child_m["since"] == "2026-11-16"
    # A newly created module with no earlier activity uses its creation date (2026-11-19 in Asia/Shanghai)
    fresh_id = mutate(db, "create", name="Brand new module", parent_id=None)["id"]
    fresh_scope = sub_scope.model_copy(update={
        "directory": {**sub_scope.directory, fresh_id: projection.DirectoryEntry(
            source_id="module:" + str(uuid4()), alias="New mod")},
        "summary_module_ids": [*sub_scope.summary_module_ids, fresh_id],
    })
    fresh_mat = projection.export_projection(db, fresh_scope, AS_OF, snapshot_id=SNAPSHOT, generated_at=NOW).matrix_preview()
    fresh_m = next(m for m in fresh_mat["modules"] if m["title"] == "New mod")
    assert fresh_m["since"] == "2026-11-19"

    # M8 HTML report also preserves native partial label and module since date
    out_html = tmp_path / "partial.html"
    from life_os import dashboard
    dashboard.write_report(db, out_html, timezone_name="Asia/Shanghai", as_of=AS_OF)
    html_text = out_html.read_text(encoding="utf-8")
    assert '"completion_status":"partial"' in html_text
    assert '"state_label":"部分"' in html_text
    assert '"since":"2026-11-19"' in html_text


def test_root_with_no_configured_children_keeps_complete_with_partial_activity(world):
    db, _, scope, _, _ = world
    configure(world, "root")
    for status in ("complete", "partial", "complete"):
        submit(db, activity(module_world(world, "root"), occurred_at=IN_WINDOW,
                            completion_status=status))

    mat = projection.export_projection(db, scope, AS_OF, snapshot_id=SNAPSHOT, generated_at=NOW).matrix_preview()
    parent = next(m for m in mat["modules"] if m["title"] == "Alias root")
    assert parent["days"]["2026-11-18"] == "c"
    assert (mat["daily"]["2026-11-18"]["c"], mat["daily"]["2026-11-18"]["p"]) == (2, 1)
    assert (mat["summary_7d"]["c"], mat["summary_7d"]["p"]) == (2, 1)


def test_matrix_30d_orders_siblings_by_created_at_ascending(tmp_path, monkeypatch):
    times = iter([
        "2026-11-10T01:00:00Z",
        "2026-11-10T02:00:00Z",
        "2026-11-10T03:00:00Z",
        "2026-11-10T04:00:00Z",
    ])
    monkeypatch.setattr(service, "now", lambda: next(times))
    db = tmp_path / "life-os.sqlite3"
    storage.initialize(db)

    root_old = mutate(db, "create", name="Zzz 旧父模块", parent_id=None)["id"]
    child_old = mutate(db, "create", name="Z-旧子模块", parent_id=root_old)["id"]
    root_new = mutate(db, "create", name="Aaa 新父模块", parent_id=None)["id"]
    child_new = mutate(db, "create", name="A-新子模块", parent_id=root_old)["id"]

    scope = projection.Scope.model_validate({
        "timezone": "Asia/Shanghai",
        "summary_approved": False,
        "summary_module_ids": [],
        "directory": {
            root_old: {"source_id": "module:" + str(uuid4()), "alias": "Zzz 旧父模块"},
            child_old: {"source_id": "module:" + str(uuid4()), "alias": "Z-旧子模块"},
            root_new: {"source_id": "module:" + str(uuid4()), "alias": "Aaa 新父模块"},
            child_new: {"source_id": "module:" + str(uuid4()), "alias": "A-新子模块"},
        },
        "sensitive_branch_ids": [],
        "sensitive_history_ids": [],
    })

    matrix = projection.export_projection(
        db, scope, AS_OF, snapshot_id=SNAPSHOT, generated_at=NOW
    ).matrix_preview()
    assert [(m["title"], m["depth"]) for m in matrix["modules"]] == [
        ("Zzz 旧父模块", 0),
        ("Z-旧子模块", 1),
        ("A-新子模块", 1),
        ("Aaa 新父模块", 0),
    ]


def test_matrix_schedule_validation_widget_state_and_fact_integrity(world):
    db, ids, scope, _, _ = world
    configure(world, "root", "child")

    # Schedule validation rejects invalid dates, duplicate/out-of-range weekdays, empty or duplicate rule lists.
    for bad in (
        {"effective_from": "2026-02-30", "weekdays": [1]},
        {"effective_from": "2026-11-16", "weekdays": [1, 1]},
        {"effective_from": "2026-11-16", "weekdays": [0]},
        {"effective_from": "2026-11-16", "weekdays": [8]},
        [],
        [{"effective_from": "2026-11-16", "weekdays": [1]}, {"effective_from": "2026-11-16", "weekdays": [2]}],
    ):
        with pytest.raises(ValueError):
            projection.DirectoryEntry.model_validate({
                "source_id": "module:" + str(uuid4()),
                "alias": "Bad",
                "schedule": bad,
            })

    # Root has a 2-rule schedule history (unordered input gets sorted); child is explicitly unscheduled from 2026-11-17.
    # Sensitive branch schedule must never enter matrix_30d.
    root_entry = scope.directory[ids["root"]].model_copy(update={
        "schedule": [
            projection.ScheduleRule(effective_from="2026-11-18", weekdays=[1, 2, 3, 4, 5, 6, 7]),
            projection.ScheduleRule(effective_from="2026-11-16", weekdays=[5, 1, 3]),
        ],
    })
    child_entry = scope.directory[ids["child"]].model_copy(update={
        "schedule": projection.ScheduleRule(effective_from="2026-11-17", weekdays=[]),
    })
    sens_entry = projection.DirectoryEntry(
        source_id="module:" + str(uuid4()),
        alias="Sensitive",
        schedule=projection.ScheduleRule(effective_from="2026-11-16", weekdays=[1, 2, 3, 4, 5]),
    )
    plain_entry = projection.DirectoryEntry(
        source_id="module:" + str(uuid4()),
        alias="Alias stats",
    )
    sched_scope = scope.model_copy(update={
        "directory": {
            **scope.directory,
            ids["root"]: root_entry,
            ids["child"]: child_entry,
            ids["stats"]: plain_entry,
            ids["branch"]: sens_entry,
        },
        "summary_module_ids": [ids["root"], ids["child"], ids["stats"]],
    })

    # 2026-11-17 (Tue): root is unscheduled (Mon/Wed/Fri rule), child is explicitly unscheduled ([]).
    # Real outcome on root (complete) + child (incomplete) -> root keeps 'c' (03cd27a), child keeps 'i'.
    submit(db, activity(module_world(world, "root"), occurred_at="2026-11-17T20:00:00+08:00", completion_status="complete"))
    submit(db, activity(module_world(world, "child"), occurred_at="2026-11-17T20:30:00+08:00", completion_status="incomplete"))
    # 2026-11-18 (Wed): child has an explicit 'unknown' activity on an explicitly unscheduled day -> preserved as 'u' in days
    # so schedule display never hides a recorded activity.
    submit(db, activity(module_world(world, "child"), occurred_at="2026-11-18T12:00:00+08:00", completion_status="unknown"))

    proj = projection.export_projection(db, sched_scope, AS_OF, snapshot_id=SNAPSHOT, generated_at=NOW)
    mat = proj.matrix_preview()
    assert not any(m["title"] == "Sensitive" for m in mat["modules"])

    root_m = next(m for m in mat["modules"] if m["title"] == "Alias root")
    child_m = next(m for m in mat["modules"] if m["title"] == "Alias child")
    other_m = next(m for m in mat["modules"] if m["title"] == "Alias stats")

    # Sorted schedule rules emitted; unconfigured module omits 'schedule' for backward compatibility.
    assert root_m["schedule"] == [
        {"effective_from": "2026-11-16", "weekdays": [1, 3, 5]},
        {"effective_from": "2026-11-18", "weekdays": [1, 2, 3, 4, 5, 6, 7]},
    ]
    assert child_m["schedule"] == {"effective_from": "2026-11-17", "weekdays": []}
    assert "schedule" not in other_m

    # Display states ('off', 'w', 'pre') are NEVER written into factual days or summary counts.
    assert root_m["days"] == {"2026-11-17": "c", "2026-11-18": "u"}
    assert child_m["days"] == {"2026-11-17": "i", "2026-11-18": "u"}
    assert all(code in ("c", "p", "i", "n", "u") for m in mat["modules"] for code in m["days"].values())
    assert (mat["summary_7d"]["activity"], mat["summary_7d"]["c"], mat["summary_7d"]["i"], mat["summary_7d"]["u"]) == (3, 1, 1, 1)
    assert mat["daily"]["2026-11-17"]["c"] == 1 and mat["daily"]["2026-11-17"]["i"] == 1
    assert "2026-11-16" not in mat["daily"]
