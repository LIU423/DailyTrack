"""Import the Notion Inbox and publish or reconcile the approved projection."""

import hashlib
import json
from importlib.resources import files
import os
import sqlite3
from collections import defaultdict
from contextlib import suppress
from datetime import timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from pydantic import Field

from . import dashboard, notion_api as api, notion_dashboard, notion_inbox, planning, service
from .contracts import ContractError, StrictModel, load_json
from .projection import (BATCH_KEYS, MODULES, SUMMARY, SUMMARY_IDS, Config, Destination,
                         Projection, SnapshotId, canonical, exact_milliseconds,
                         export_projection, extract_schedules, milliseconds, minutes, read_snapshot, render_projection, timestamp)

TABLES = (MODULES, SUMMARY)
ROW_METADATA = {"snapshot_id", "generated_at"}


def atomic_write(path, data):
    pending_file = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            pending_file = Path(temporary.name)
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(pending_file, path)
    finally:
        if pending_file is not None:
            with suppress(OSError):
                pending_file.unlink(missing_ok=True)


class Publication(StrictModel):
    snapshot_id: SnapshotId
    published_at: str
    summary_scope: str


class State(StrictModel):
    destination: Destination
    pending: dict[str, list[str]] = Field(default_factory=dict)
    last_success: Publication | None = None
    dashboard_block_ids: list[str] = Field(default_factory=list)
    dashboard_assets_hash: str | None = None
    widget_snapshot_block_id: str | None = None


class Journal:
    """Keep create intents and the most recent verified summary success locally."""

    def __init__(self, path, destination):
        self.path = path
        try:
            try:
                raw = path.read_text(encoding="utf-8")
            except FileNotFoundError:
                self.state = State(destination=destination)
            else:
                self.state = State.model_validate(load_json(raw))
            old = self.state.destination
            if (old.modules_data_source_id, old.summary_data_source_id, old.dashboard_page_id) != (
                destination.modules_data_source_id, destination.summary_data_source_id, destination.dashboard_page_id
            ):
                raise ValueError
            if old != destination:
                if old.widget_state_page_id != destination.widget_state_page_id:
                    self.state.widget_snapshot_block_id = None
                self.state.destination = destination
            if self.state.last_success:
                exact_milliseconds(self.state.last_success.published_at)
        except (OSError, ValueError):
            raise ContractError("NOTION_STATE", "Invalid local publication state or destination binding") from None

    def save(self):
        try:
            atomic_write(self.path, canonical(self.state.model_dump(mode="json")))
        except OSError:
            raise ContractError("NOTION_STATE", "Could not save local publication state") from None

    def has_intent(self, table, source_id):
        return source_id in self.state.pending.get(table, ())

    def set_intent(self, table, source_id, pending):
        ids = set(self.state.pending.get(table, ()))
        if pending:
            ids.add(source_id)
        else:
            ids.discard(source_id)
        self.state.pending[table] = sorted(ids)
        self.save()


def summary_batch(rows):
    if len(rows) != 2 or any(row is None for row in rows):
        return None
    first, second = rows
    if {first["source_id"], second["source_id"]} != SUMMARY_IDS.keys():
        return None
    if any(first[key] != second[key] for key in BATCH_KEYS):
        return None
    return {key: first[key] for key in BATCH_KEYS}


class Adapter:
    def __init__(self, path, config, *, client=None, state_path=None, config_path=None):
        self.path = path
        self.config = Config.model_validate(config)
        self.client = client
        self.state_path = state_path
        self.config_path = Path(config_path) if config_path is not None else None

    def save_config(self, config):
        try:
            atomic_write(self.config_path, (config.model_dump_json(indent=2) + "\n").encode("utf-8"))
        except OSError:
            raise ContractError("NOTION_CONFIG", "Could not save the promoted Inbox route") from None

    def export_projection(self, scope, as_of=None):
        return export_projection(self.path, scope, as_of, inbox=self.config.inbox)

    def load_plan(self):
        return planning.configured_manifest(self.config, self.config_path)

    def widget_snapshot(self, records, *, planning_as_of=None):
        snapshot = records.matrix_preview()
        try:
            manifest = self.load_plan()
        except ContractError as exc:
            if exc.code != "NOTION_PLANNING_UNAVAILABLE":
                raise
            return snapshot, "unavailable"
        if manifest is None:
            return snapshot, "disabled"
        cutoff = records.as_of if planning_as_of is None else planning_as_of
        local_day = timestamp(cutoff).astimezone(ZoneInfo(manifest.timezone)).date()
        today = local_day.isoformat()
        dates = [(local_day - timedelta(days=offset)).isoformat() for offset in range(29, -1, -1)]
        days = {}
        for day in dates:
            fragment = planning.preview(self.path, manifest, day=day, as_of=cutoff, scope=self.config.scope)
            if (day == today or fragment["plan_revision"] is not None
                    or fragment["day_mode"] not in ("work", None)):
                days[day] = fragment
        return {**snapshot, "planning": days[today], "planning_days": days}, "included"

    def require_destination(self):
        if not self.config.live_enabled or self.config.destination is None or self.client is None or self.state_path is None:
            raise ContractError("NOTION_DISABLED", "Enable an approved Notion destination in the local configuration")
        return self.config.destination

    def import_staged_changes(self, *, dry_run=False):
        if not self.config.live_enabled or self.config.inbox is None or self.client is None:
            raise ContractError("NOTION_DISABLED", "Enable an approved Notion Inbox in the local configuration")
        return notion_inbox.Importer(self.path, self.config, client=self.client, dry_run=dry_run,
                                     config_saver=self.save_config if self.config_path is not None else None,
                                     load_plan=self.load_plan).run()

    def sync(self, as_of=None, *, html=None):
        self.require_destination()
        pull = self.import_staged_changes()
        report = {"complete": False, "pull": pull, "push": None, "html": None}
        if not pull["complete"]:
            return report

        stage = "push"
        try:
            effective_as_of = service.now() if as_of is None else as_of
            cutoff = minutes(timestamp(effective_as_of))
            report[stage] = self.push(effective_as_of)
            if not report[stage]["complete"]:
                return report
            if html is not None:
                stage = "html"
                report[stage] = dashboard.write_report(self.path, html, timezone_name=self.config.scope.timezone,
                                                      as_of=cutoff, schedules=extract_schedules(self.config))["result"]
        except ContractError as exc:
            report[stage] = {"complete": False, "error": {"code": exc.code}}
            return report
        except (sqlite3.Error, OSError) as exc:
            report[stage] = {"complete": False, "error": {"code": notion_inbox.storage_error(exc)}}
            return report
        except (ValueError, OverflowError):
            report[stage] = {"complete": False, "error": {"code": "VALIDATION_ERROR"}}
            return report
        report["complete"] = True
        return report

    def validate_destinations(self, destination):
        for table in TABLES:
            api.validate_schema(self.client, table, destination.data_source(table))

    def matching_page(self, destination, table, source_id):
        matches = list(api.pages(self.client, destination.data_source(table), source_id))
        if len(matches) > 1:
            raise api.NotionError("NOTION_DUPLICATE", "More than one page has the expected source_id")
        if matches:
            _, properties = matches[0]
            if api.row_source(properties) != source_id or not api.owned(table, properties):
                raise api.NotionError("NOTION_CONFLICT", "Page identity or projection protocol differs")
            return matches[0]
        return None

    def ensure_page(self, destination, journal, table, record, match, *, icon=None):
        source_id = record["source_id"]
        if match:
            if journal.has_intent(table, source_id):
                journal.set_intent(table, source_id, False)
            return match
        if journal.has_intent(table, source_id):
            raise api.NotionError("NOTION_CREATE_UNCONFIRMED", "A previous create still needs confirmation")
        properties = api.encode(table, record)
        journal.set_intent(table, source_id, True)
        try:
            self.client.create(destination.data_source(table), properties, icon=icon)
        except api.NotionError as exc:
            if exc.rejected:
                journal.set_intent(table, source_id, False)
                raise
            # A lost response may still have created the page.
        try:
            match = self.matching_page(destination, table, source_id)
        except api.NotionError as exc:
            if exc.code in ("NOTION_DUPLICATE", "NOTION_CONFLICT"):
                raise
            match = None
        if not match:
            raise api.NotionError("NOTION_CREATE_UNCONFIRMED", "The created page could not be confirmed")
        journal.set_intent(table, source_id, False)
        return match

    def _publish_widget_snapshot(self, destination, journal, records, snapshot):
        state_page_id = destination.widget_state_page_id
        if not state_page_id:
            return
        api.validate_page(self.client, state_page_id)
        block = notion_dashboard.widget_snapshot_block(records, snapshot=snapshot)
        def read_snapshots():
            snapshots = {}
            for item in api.list_blocks(self.client, state_page_id, details=True):
                if item["type"] != "code":
                    continue
                raw = "".join(part.get("plain_text", part.get("text", {}).get("content", ""))
                              for part in item.get("code", {}).get("rich_text", []))
                try:
                    payload = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(payload, dict) and payload.get("marker") == "DAILYTRACK_WIDGET_SNAPSHOT_V1":
                    snapshots[item["id"]] = payload
            return snapshots

        existing = read_snapshots()
        if len(existing) > 1:
            raise api.NotionError("CONFLICT", "Widget State has multiple snapshots")
        if existing:
            snapshot_id, = existing
            self.client.update_block(snapshot_id, {"code": block["code"]})
        else:
            response = self.client.append_children(state_page_id, [block])
            snapshot_id, = api.created_block_ids(response, ["code"])
        if read_snapshots() != {snapshot_id: snapshot}:
            raise api.NotionError("NOTION_RESPONSE", "Widget State snapshot could not be confirmed")
        journal.state.widget_snapshot_block_id = snapshot_id
        journal.save()

    def _publish_dashboard(self, destination, journal, records):
        page_id = destination.dashboard_page_id
        api.validate_page(self.client, page_id)
        if destination.widget_embed_url:
            rendered = notion_dashboard.render_embed_dashboard_blocks(
                records, destination.widget_embed_url, timezone_name=self.config.scope.timezone)
        else:
            rendered = notion_dashboard.render_dashboard_blocks(records, timezone_name=self.config.scope.timezone)
        tracked = set(journal.state.dashboard_block_ids)
        existing = list(api.list_blocks(self.client, page_id))
        existing_ids = {bid for bid, _ in existing}
        deletable = [bid for bid, btype in existing
                     if bid in tracked and btype not in ("child_database", "child_page")]
        response = self.client.append_children(page_id, rendered["blocks"], position={"type": "start"})
        expected_types = [block["type"] for block in rendered["blocks"]]
        new_ids = api.created_block_ids(response, expected_types, existing_ids=existing_ids)
        journal.state.dashboard_block_ids = [*new_ids, *deletable]
        journal.save()
        for bid in deletable:
            self.client.delete_block(bid)
        journal.state.dashboard_block_ids = new_ids
        journal.save()
        self._apply_dashboard_branding(page_id, destination, journal, rendered["icon"])

    def _apply_dashboard_branding(self, page_id, destination, journal, fallback_emoji):
        pkg = files(__package__)
        icon_res = pkg.joinpath("_notion_icon.png")
        cover_res = pkg.joinpath("_notion_cover.jpg")
        use_cover = destination.dashboard_cover
        if hasattr(self.client, "upload_file") and icon_res.is_file() and (not use_cover or cover_res.is_file()):
            icon_bytes = icon_res.read_bytes()
            cover_bytes = cover_res.read_bytes() if use_cover else b"no-cover"
            digest = hashlib.sha256(icon_bytes + cover_bytes).hexdigest()[:16]
            if journal.state.dashboard_assets_hash == digest:
                return
            icon_id = self.client.upload_file("dailytrack-icon.png", "image/png", icon_bytes)
            if use_cover:
                cover_id = self.client.upload_file("dailytrack-cover.jpg", "image/jpeg", cover_bytes)
                self.client.update(
                    page_id,
                    icon=api.file_upload_object(icon_id),
                    cover=api.file_upload_object(cover_id),
                )
            else:
                self.client.update(page_id, icon=api.file_upload_object(icon_id), clear_cover=True)
            journal.state.dashboard_assets_hash = digest
            journal.save()
        else:
            self.client.update(page_id, icon=api.emoji_icon(fallback_emoji), clear_cover=not use_cover)

    def verify_table(self, destination, table, expected, page_ids, results):
        for source_id, row in expected.items():
            try:
                match = self.matching_page(destination, table, source_id)
                if not match or match[0] != page_ids[source_id] or api.decode(table, match[1]) != row:
                    raise api.NotionError("NOTION_READBACK", "Notion read-back differs from the projection")
            except api.NotionError as exc:
                exc.source_id = source_id
                raise
            results[table][source_id] = "confirmed"

    def upsert_projection(self, records):
        """Check a supplied batch against one fresh snapshot before any remote request."""
        if not isinstance(records, Projection):
            raise ContractError("VALIDATION_ERROR", "Expected a local projection batch")
        snapshot = read_snapshot(self.path, self.config.scope)
        metadata = {"generated_at": records.generated_at, "snapshot_id": records.snapshot_id}
        current = render_projection(snapshot, records.as_of, **metadata, inbox=self.config.inbox)
        if current != records:
            if self.config.inbox is None or records != render_projection(snapshot, records.as_of, **metadata):
                raise ContractError("CONFLICT", "Projection differs from the current approved local projection")
        return self._publish(current)

    def push(self, as_of=None):
        """The CLI generates and publishes its batch directly from one snapshot."""
        cutoff = service.now() if as_of is None else as_of
        return self._publish(self.export_projection(self.config.scope, cutoff), planning_as_of=cutoff)

    def _publish(self, records, *, planning_as_of=None):
        expected = {table: {row["source_id"]: row for row in rows}
                    for table, rows in records.preview().items()}
        destination = self.require_destination()
        journal = Journal(self.state_path, destination)
        results = {table: dict.fromkeys(expected[table], "pending") for table in TABLES}
        summary_status = "pending" if expected[SUMMARY] else "paused"
        dashboard_status = "pending" if destination.dashboard_page_id else "skipped"
        report = {"tables": results, "summary_status": summary_status, "dashboard_status": dashboard_status,
                  "error": None, "complete": False}
        if not any(expected.values()) and not destination.dashboard_page_id and not destination.widget_state_page_id:
            report["complete"] = True
            return report
        table, source_id = None, None
        try:
            if any(expected.values()):
                self.validate_destinations(destination)
            matches = {key: {} for key in TABLES}
            for table in TABLES:
                for source_id in expected[table]:
                    matches[table][source_id] = self.matching_page(destination, table, source_id)
                    if matches[table][source_id] is None and journal.has_intent(table, source_id):
                        raise api.NotionError("NOTION_CREATE_UNCONFIRMED", "A previous create still needs confirmation")
            table = MODULES
            module_ids, module_properties = {}, {}
            for source_id, row in expected[table].items():
                placeholder = {**row, "parent_source_id": None, "parent": []}
                icon = api.emoji_icon(notion_dashboard.MODULE_ICONS[row["module_state"]])
                module_ids[source_id], module_properties[source_id] = self.ensure_page(
                    destination, journal, table, placeholder, matches[table][source_id], icon=icon)
                results[table][source_id] = "present"
            modules = {}
            for source_id, row in expected[table].items():
                parent = row["parent_source_id"]
                final = {**row, "parent": [module_ids[parent]] if parent else []}
                modules[source_id] = final
                if api.decode(table, module_properties[source_id]) != final:
                    results[table][source_id] = "update_attempted"
                    icon = api.emoji_icon(notion_dashboard.MODULE_ICONS[row["module_state"]])
                    self.client.update(module_ids[source_id], api.encode(table, final), icon=icon)
            source_id = None
            self.verify_table(destination, table, modules, module_ids, results)

            table = SUMMARY
            summary_ids = {}
            for source_id, row in expected[table].items():
                icon = api.emoji_icon(notion_dashboard.SUMMARY_ICONS[source_id])
                page_id, properties = self.ensure_page(
                    destination, journal, table, row, matches[table][source_id], icon=icon)
                summary_ids[source_id] = page_id
                results[table][source_id] = "present"
                if api.decode(table, properties) != row:
                    results[table][source_id] = "update_attempted"
                    self.client.update(page_id, api.encode(table, row), icon=icon)
            source_id = None
            self.verify_table(destination, table, expected[table], summary_ids, results)
            if expected[table]:
                first = next(iter(expected[table].values()))
                journal.state.last_success = Publication(snapshot_id=first["snapshot_id"],
                    published_at=milliseconds(timestamp(service.now())), summary_scope=records.summary_scope)
                journal.save()
                report["summary_status"] = "confirmed"
            if destination.widget_state_page_id:
                table, source_id = "WidgetSnapshot", destination.widget_state_page_id
                snapshot, planning_status = self.widget_snapshot(records, planning_as_of=planning_as_of)
                self._publish_widget_snapshot(destination, journal, records, snapshot)
                if self.config.planning_manifest is not None:
                    report["planning_status"] = planning_status
            if destination.dashboard_page_id:
                table, source_id = "Dashboard", destination.dashboard_page_id
                self._publish_dashboard(destination, journal, records)
                report["dashboard_status"] = "confirmed"
            report["complete"] = True
        except ContractError as exc:
            report["error"] = {"code": exc.code, "table": table,
                               "source_id": getattr(exc, "source_id", None) or source_id}
        return report

    def reconcile(self):
        destination = self.require_destination()
        journal = Journal(self.state_path, destination)
        self.validate_destinations(destination)
        remote = {}
        for table in TABLES:
            remote[table] = defaultdict(list)
            for page_id, properties in api.pages(self.client, destination.data_source(table)):
                remote[table][api.row_source(properties)].append((page_id, api.decode(table, properties)))

        summary_matches = [remote[SUMMARY].get(sid, []) for sid in SUMMARY_IDS]
        visible_summaries = [matches[0][1] if len(matches) == 1 else None for matches in summary_matches]
        batch = summary_batch(visible_summaries)
        reference = batch or next((row for row in visible_summaries if row is not None), None)
        snapshot = read_snapshot(self.path, self.config.scope)

        def at_cutoff(row):
            metadata = {key: row[key] for key in ROW_METADATA} if row else {}
            return render_projection(snapshot, row["as_of"] if row else None, **metadata)

        projection = at_cutoff(reference)
        local = projection.preview()
        summary_at_cutoff = {projection.as_of: {row["source_id"]: row for row in local[SUMMARY]}}
        last = journal.state.last_success
        partial = any(summary_matches) and batch is None
        directory_batches = set()
        audit = {}
        for table in TABLES:
            expected = {row["source_id"]: row for row in local[table]}
            current = remote[table]
            unique_pages = {sid: current[sid][0][0] for sid in expected if len(current.get(sid, ())) == 1}
            audit[table] = {"missing": sorted(expected.keys() - current.keys()),
                            "duplicate": sorted(sid for sid in expected if len(current.get(sid, ())) > 1),
                            "obsolete_rows": sum(len(rows) for sid, rows in current.items() if sid not in expected),
                            "obsolete_duplicate_rows": sum(len(rows) for sid, rows in current.items()
                                                           if sid is not None and sid not in expected and len(rows) > 1),
                            "invalid": [], "differences": {},
                            "unresolved_creates": len(journal.state.pending.get(table, ()))}
            for sid in sorted(unique_pages):
                row = current[sid][0][1]
                if row is None:
                    audit[table]["invalid"].append(sid)
                    continue
                desired = expected[sid]
                if table == MODULES:
                    directory_batches.add((row["snapshot_id"], row["generated_at"]))
                    if batch and any(row[key] != batch[key] for key in ROW_METADATA):
                        partial = True
                    parent = desired["parent_source_id"]
                    desired = {**desired, "parent": [unique_pages.get(parent)] if parent else []}
                else:
                    cutoff = row["as_of"]
                    if cutoff not in summary_at_cutoff:
                        summary_at_cutoff[cutoff] = {
                            item["source_id"]: item for item in at_cutoff(row).preview()[SUMMARY]
                        }
                    desired = summary_at_cutoff[cutoff][sid]
                fields = sorted(key for key in desired if key not in ROW_METADATA and desired[key] != row[key])
                if fields:
                    audit[table]["differences"][sid] = fields
        if len(directory_batches) > 1 or ((batch or directory_batches) and local[MODULES]
                and any(audit[MODULES][key] for key in ("missing", "duplicate", "invalid"))):
            partial = True
        scope_state = "unknown"
        stale = None
        if not local[SUMMARY]:
            scope_state = "paused"
        elif batch and last and batch["snapshot_id"] == last.snapshot_id:
            scope_state = "current" if last.summary_scope == projection.summary_scope else "changed"
        if batch:
            zone = ZoneInfo(batch["timezone"])
            stale = timestamp(batch["as_of"]).astimezone(zone).date() < timestamp(service.now()).astimezone(zone).date()
        status = ("paused" if not local[SUMMARY] else "incomplete" if partial and batch is None else
                  "missing" if batch is None else "stale" if stale else "current")
        return {"tables": audit, "summary_batch": batch, "summary_scope": scope_state, "summary_status": status, "stale": stale,
                "partial_batch": partial, "last_successful_publish_at": last.published_at if last else None}
