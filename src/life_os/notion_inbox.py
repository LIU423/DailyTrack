"""Import independently approved activities and module promotions from Notion."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo

from . import domain, notion_api as api, planning, service, storage
from .contracts import ContractError, parse
from .projection import (Config, DirectoryEntry, InboxRoute, TIME, UUID4_PATTERN, minutes,
                         nonblank_alias, sensitive_modules, timestamp)

SOURCE_ID = re.compile(f"inbox:{UUID4_PATTERN}")
FOCUS_REF = re.compile(rf"dailytrack:focus:v1:[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}:[1-9][0-9]{{0,15}}:{UUID4_PATTERN}")
ROUTE_KEY = re.compile(r"[a-z][a-z0-9_-]{0,47}")
INSTANT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                     r"(?:\.[0-9]{1,3})?(?:Z|[+-][0-9]{2}:?[0-9]{2})")
PROPERTIES = api.PROPERTIES[api.INBOX]
RESULT_FIELDS = {key: PROPERTIES[key] for key in ("status", "command_id", "imported_at", "error_code")}
INVALID_PROPERTY = (AttributeError, KeyError, TypeError, ValueError, OverflowError)
INBOX_PROVENANCE = {"channel": "agent", "client_id": "dailytrack-notion", "actor": "notion-inbox"}
NOTE_FIELDS = [{"name": "note", "value_type": "text", "required": False}]
BACKFILL_FIELDS = ("fields", "source_timezone", "completion_status", "evidence_status", "confirmation")


def read_value(properties, key):
    kind = PROPERTIES[key]
    if kind == "date" and properties[key][kind] is not None:
        if not INSTANT.fullmatch(properties[key][kind]["start"]):
            raise ValueError
    return api.value_of(properties, key, kind)


def has_result(properties, result):
    try:
        return all(read_value(properties, key) == value for key, value in result.items())
    except INVALID_PROPERTY:
        return False


def source_of(properties):
    source_id = api.row_source(properties)
    return source_id if source_id and SOURCE_ID.fullmatch(source_id) else None


def sort_key(item):
    page_id, properties = item
    try:
        issued_at = read_value(properties, "issued_at")
    except INVALID_PROPERTY:
        issued_at = None
    return issued_at or "~", source_of(properties) or "~", page_id


def decode(properties):
    row = {key: read_value(properties, key) for key in PROPERTIES}
    row["focus_ref"] = (api.value_of(properties, "focus_ref", api.FOCUS_PROPERTIES["focus_ref"])
                        if "focus_ref" in properties else None)
    title = row["title"]
    if (type(row["schema_version"]) is not int or row["schema_version"] != 1
            or not row["source_id"] or not SOURCE_ID.fullmatch(row["source_id"])
            or not isinstance(title, str) or not (1 <= len(title) <= 60)
            or row["status"] != api.STAGED
            or not row["route_key"] or not ROUTE_KEY.fullmatch(row["route_key"])
            or row["issued_at"] is None
            or any(row[key] is not None for key in RESULT_FIELDS if key != "status")):
        raise ValueError
    nonblank_alias(title)
    if row["command_type"] == api.PROMOTE_COMMAND:
        if row["focus_ref"] is not None:
            raise ValueError
        return decode_promotion(row, properties)
    for key in ("command_type", "occurrence_basis", "completion_status", "evidence_status"):
        if key == "completion_status" and row[key] is None:
            continue
        if row[key] not in api.SELECTS[api.INBOX][key]:
            raise ValueError
    occurred = row["occurred_at"]
    if ((occurred is None) != (row["occurrence_basis"] == "unknown")
            or (row["confirmed_at"] is not None) != (row["evidence_status"] == "confirmed")):
        raise ValueError
    if occurred is not None:
        if not INSTANT.fullmatch(occurred):
            raise ValueError
        TIME.validate_python(occurred, strict=True)
    if row["focus_ref"] is not None and (
        not FOCUS_REF.fullmatch(row["focus_ref"]) or occurred is None or row["confirmed_at"] is None
    ):
        raise ValueError
    return row


def decode_promotion(row, properties):
    if (row["title"].splitlines() != [row["title"]] or row["evidence_status"] != "confirmed"
            or row["confirmed_at"] is None or row["occurred_at"] is not None
            or row["occurrence_basis"] not in (None, "unknown") or row["completion_status"] is not None):
        raise ValueError
    parent = api.value_of(properties, "parent_route_key", api.PROMOTE_PROPERTIES["parent_route_key"])
    if parent and not parent.strip():
        parent = None
    if parent is not None and not ROUTE_KEY.fullmatch(parent):
        raise ValueError
    raw = api.value_of(properties, "migrate_source_ids", api.PROMOTE_PROPERTIES["migrate_source_ids"])
    ids = list(dict.fromkeys(sid for sid in re.split(r"[,\s]+", raw or "") if sid))
    if (len(ids) > 100 or row["source_id"] in ids
            or any(not SOURCE_ID.fullmatch(sid) for sid in ids)):
        raise ValueError
    row.update(parent_route_key=parent, migrate_source_ids=ids)
    return row


def deterministic_uuid4(seed: str) -> str:
    return str(UUID(bytes=hashlib.sha256(seed.encode("utf-8")).digest()[:16], version=4))


def command_for(row, route):
    source_id = row["source_id"]
    source_ref = source_id
    if row["occurrence_basis"] == "date_convention":
        occurred = TIME.validate_python(row["occurred_at"], strict=True)
        local = occurred.astimezone(ZoneInfo(route.timezone))
        if (occurred.time() != time(22) or local.time() != time(22)
                or occurred.utcoffset() != local.utcoffset()):
            raise ValueError
        source_ref += ":date_convention"
    confirmation = None
    if row["confirmed_at"] is not None:
        confirmation = {"actor": route.confirmer_alias, "confirmed_at": row["confirmed_at"],
                        "reference": row.get("focus_ref") or source_id}
    return parse(json.dumps({
        "schema_version": 1, "command_type": "activity.record", "command_id": source_id.removeprefix("inbox:"),
        "issued_at": row["issued_at"], "provenance": {**INBOX_PROVENANCE, "source_ref": source_ref},
        "payload": {"module_id": route.module_id, "event_type_id": route.event_type_id,
                    "definition_revision": route.definition_revision, "fields": {}, "source_timezone": None,
                    "occurred_at": row["occurred_at"], "completion_status": row["completion_status"],
                    "evidence_status": row["evidence_status"], "confirmation": confirmation},
    }))


def excluded_for(modules, scope):
    if (set(scope.sensitive_branch_ids) | set(scope.sensitive_history_ids)) - modules.keys():
        raise ContractError("NOTION_INBOX_SCOPE", "Inbox sensitive scope contains an unknown module")
    return sensitive_modules(modules, scope)


def admit(conn, command, route, scope, *, replay):
    modules = service.read_modules(conn)
    excluded = excluded_for(modules, scope)
    if (route.module_id not in modules or route.module_id in excluded
            or (not replay and (not route.enabled or domain.effective_state(modules, route.module_id) != "active"))):
        raise ContractError("ROUTE_UNAVAILABLE", "Inbox route is unavailable")
    if not replay:
        try:
            definition = service.read_record_definition(conn, route.module_id, route.event_type_id,
                                                        route.definition_revision, "event_types")
            domain.validate_activity(command.payload.fields, definition)
        except ContractError:
            raise ContractError("LOCAL_REJECTED", "Pinned definition does not accept the Inbox activity") from None


def preview(path, command, guard):
    with closing(storage.connect(path, readonly=True)) as conn:
        conn.execute("BEGIN")
        storage.check_version(conn)
        receipt = service.replay_receipt(conn, command)
        guard(conn, replay=receipt is not None)
        return receipt


def storage_error(exc):
    if getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        return "STORAGE_BUSY"
    return "STORAGE_ERROR"


def backfill_targets(conn, source_ids, excluded):
    targets = {}
    for sid in source_ids:
        command_id = sid.removeprefix("inbox:")
        receipt = conn.execute("SELECT response FROM receipts WHERE command_id = ?", (command_id,)).fetchone()
        result = json.loads(receipt["response"])["result"] if receipt else {}
        event_id = result.get("event_id")
        if not event_id or "event_type_id" not in result or result.get("revision") != 1 or event_id in targets:
            raise ContractError("LOCAL_REJECTED", "Backfill requires distinct imported activity records")
        revisions = [json.loads(row["record"]) for row in conn.execute(
            "SELECT record FROM activity_revisions WHERE event_id = ? ORDER BY revision DESC", (event_id,))]
        if not revisions or revisions[-1]["command_id"] != command_id:
            raise ContractError("LOCAL_REJECTED", "Backfill activity has no matching original record")
        latest = revisions[0]
        if latest["module_id"] in excluded:
            raise ContractError("ROUTE_UNAVAILABLE", "Backfill activity belongs to an excluded module")
        if conn.execute("SELECT 1 FROM metric_revisions WHERE event_id = ? LIMIT 1", (event_id,)).fetchone():
            raise ContractError("LOCAL_REJECTED", "Backfill activity has linked metrics")
        if latest["verification"] is not None:
            raise ContractError("LOCAL_REJECTED", "Backfill activity has revision-bound verification")
        domain.validate_activity(latest["fields"], {"fields": NOTE_FIELDS})
        targets[event_id] = (sid, revisions)
    return targets


def promotion_command(row, command_type, command_id, source_ref, payload, *, provenance=INBOX_PROVENANCE):
    return parse(json.dumps({
        "schema_version": 1, "command_type": command_type, "command_id": command_id,
        "issued_at": row["issued_at"], "provenance": {**provenance, "source_ref": source_ref},
        "payload": payload,
    }))


def copy_activity(conn, row, sid, revisions, module_id, event_type_id, recorded_at):
    latest = revisions[0]
    occurred_at = latest["occurred_at"]
    if occurred_at is not None:
        offset = datetime.fromisoformat("2000-01-01T00:00:00" + latest["occurred_offset"]).tzinfo
        occurred_at = timestamp(occurred_at).astimezone(offset).isoformat()
    source_ref = sid
    if any((rev["provenance"]["source_ref"] or "").endswith(":date_convention")
           for rev in (latest, revisions[-1])):
        source_ref += ":date_convention"
    command = promotion_command(
        row, "activity.record", deterministic_uuid4(f"{row['source_id']}:migrate:{sid}"), source_ref,
        {**{key: latest[key] for key in BACKFILL_FIELDS}, "occurred_at": occurred_at, "verification": None,
         "module_id": module_id, "event_type_id": event_type_id, "definition_revision": 1},
        provenance=latest["provenance"],
    )
    copied = service.apply_with_receipt(conn, command, recorded_at)["result"]
    return copied["event_id"], latest


def apply_promotion(conn, row, command, targets, event_type_id):
    recorded_at = service.now()
    receipt = service.apply_with_receipt(conn, command, recorded_at)
    mid = receipt["result"]["id"]
    module = conn.execute("SELECT name, parent_id, state FROM modules WHERE id = ?", (mid,)).fetchone()
    if module is None or tuple(module) != (
        command.payload.name, str(command.payload.parent_id) if command.payload.parent_id else None, "active"
    ):
        raise ContractError("STORAGE_ERROR", "Could not verify the new module")
    sid = row["source_id"]
    configure = promotion_command(row, "module.configure", deterministic_uuid4(f"{sid}:configure"), sid, {
        "module_id": mid, "config": {
            "schema_version": 1, "event_types": [{"id": event_type_id, "name": "日常记录", "fields": NOTE_FIELDS}],
            "metrics": [], "task_defaults": None,
        },
    })
    service.apply_with_receipt(conn, configure, recorded_at)
    service.read_record_definition(conn, mid, event_type_id, 1, "event_types")

    copies = [copy_activity(conn, row, old_sid, revisions, mid, event_type_id, recorded_at)
              for old_sid, revisions in targets.values()]
    for event_id, original in copies:
        copy = conn.execute("SELECT record FROM activity_revisions WHERE event_id = ? AND module_id = ? "
                            "AND revision = 1", (event_id, mid)).fetchone()
        checked = (*BACKFILL_FIELDS, "occurred_at", "occurred_offset", "verification")
        if copy is None:
            raise ContractError("STORAGE_ERROR", "Backfill copy could not be found")
        stored = json.loads(copy["record"])
        if any(stored[key] != original[key] for key in checked):
            raise ContractError("STORAGE_ERROR", "Backfill copy differs from the original activity")

    for event_id, (_, revisions) in targets.items():
        for rev in revisions:  # Newest first, because each revision references its predecessor.
            deleted = conn.execute("DELETE FROM activity_revisions WHERE event_id = ? AND revision = ?",
                                   (event_id, rev["revision"]))
            if deleted.rowcount != 1:
                raise ContractError("STORAGE_ERROR", "Backfill could not remove the original activity revision")
            command_id = rev["command_id"]
            conn.execute("DELETE FROM receipts WHERE command_id = ?", (command_id,))
            # Exchange validation links receipts to results outside SQLite's foreign keys.
            if conn.execute("SELECT 1 FROM receipts WHERE command_id = ?", (command_id,)).fetchone():
                raise ContractError("STORAGE_ERROR", "Backfill could not remove the original activity receipt")
    return receipt


class Importer:
    def __init__(self, path, scope, approval=None, client=None, *, dry_run, config_saver=None, load_plan=None):
        self.path = path
        if isinstance(scope, Config) and client is None:
            client = approval
        self.config = scope if isinstance(scope, Config) else Config(scope=scope, inbox=approval)
        self.config_saver = config_saver
        self.load_plan = load_plan
        self.client = client
        self.dry_run = dry_run
        self.destination = self.approval.data_source_id

    @property
    def scope(self):
        return self.config.scope

    @property
    def approval(self):
        return self.config.inbox

    def promoted_config(self, row, module_id, event_type_id, parent_route):
        existing = self.approval.routes.get(row["route_key"])
        if existing is not None and existing.module_id != module_id:
            raise ContractError("CONFLICT", "Promotion route is already bound to another module")
        config = self.config.model_copy(deep=True)
        config.scope.directory.setdefault(module_id, DirectoryEntry(
            source_id="module:" + deterministic_uuid4(f"{row['source_id']}:directory"), alias=row["title"]))
        if config.scope.summary_approved and module_id not in config.scope.summary_module_ids:
            config.scope.summary_module_ids.append(module_id)
        if existing is None:
            first_route = next(iter(self.approval.routes.values()), None)
            confirmer = (self.approval.confirmer_alias or (parent_route and parent_route.confirmer_alias)
                         or (first_route and first_route.confirmer_alias) or "本人确认")
            config.inbox.routes[row["route_key"]] = InboxRoute(
                module_id=module_id, event_type_id=event_type_id, definition_revision=1, enabled=True,
                confirmer_alias=confirmer, timezone=parent_route.timezone if parent_route else self.scope.timezone,
                label=row["title"],
            )
        return Config.model_validate(config.model_dump())

    def promote(self, page_id, row):
        sid = row["source_id"]
        key, parent_key, migrate_ids = row["route_key"], row["parent_route_key"], row["migrate_source_ids"]
        parent = self.approval.routes.get(parent_key)
        parent_id = parent.module_id if parent else None
        event_type_id = deterministic_uuid4(f"{sid}:event_type")
        create = promotion_command(
            row, "module.create", sid.removeprefix("inbox:"),
            f"{sid}:promote:{key}:{parent_key or ''}:{','.join(migrate_ids)}",
            {"name": row["title"], "parent_id": parent_id},
        )
        with closing(storage.connect(self.path, readonly=self.dry_run)) as conn:
            storage.check_version(conn)
            conn.execute("BEGIN" if self.dry_run else "BEGIN IMMEDIATE")
            with conn:
                receipt = service.replay_receipt(conn, create)
                modules = service.read_modules(conn)
                excluded = excluded_for(modules, self.scope)
                if receipt is None:
                    if key in self.approval.routes:
                        raise ContractError("CONFLICT", "Promotion route already exists")
                    if parent_key is not None and (
                        parent is None or not parent.enabled or parent_id in excluded or parent_id not in modules
                        or domain.effective_state(modules, parent_id) != "active"
                    ):
                        raise ContractError("ROUTE_UNAVAILABLE", "Promotion parent route is unavailable")
                    targets = backfill_targets(conn, migrate_ids, excluded)
                    if self.dry_run:
                        return {"page_id": page_id, "source_id": sid, "status": "would_promote",
                                "route_key": key, "parent_route_key": parent_key, "migrate_count": len(targets)}
                    receipt = apply_promotion(conn, row, create, targets, event_type_id)
                    if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
                        raise ContractError("STORAGE_ERROR", "Promotion failed foreign key verification")
                mid = receipt["result"]["id"]
                if mid in excluded:
                    raise ContractError("ROUTE_UNAVAILABLE", "Promoted module is excluded")
                try:
                    config = self.promoted_config(row, mid, event_type_id, parent)
                except ValueError as exc:
                    raise ContractError("LOCAL_REJECTED", "Promoted route cannot be configured") from exc

        if not self.dry_run:
            if self.config_saver is not None:
                self.config_saver(config)
            self.config.scope, self.config.inbox = config.scope, config.inbox
            self.retarget_pages(migrate_ids, key)
        return self.mark(page_id, sid, receipt=receipt)

    def retarget_pages(self, source_ids, route_key):
        changes = {"route_key": route_key}
        for sid in source_ids:
            for page_id, properties in api.pages(self.client, self.destination, sid):
                if source_of(properties) != sid:
                    raise api.NotionError("NOTION_QUERY_INCOMPLETE", "Backfill lookup returned another source")
                if read_value(properties, "status") != api.IMPORTED or has_result(properties, changes):
                    continue
                response = self.client.update(page_id, api.encode_properties(changes, PROPERTIES))
                try:
                    returned_id, returned = api.page_details(response, self.destination)
                    if (returned_id != page_id or source_of(returned) != sid
                            or not has_result(returned, {"status": api.IMPORTED, **changes})):
                        raise ValueError
                except INVALID_PROPERTY:
                    raise api.NotionError("NOTION_ACK_UNCONFIRMED", "Backfill route update could not be confirmed") from None

    def mark(self, page_id, source_id, *, error=None, receipt=None):
        result = {"status": api.REVIEW if error else api.IMPORTED, "error_code": error,
                  "command_id": receipt["command_id"] if receipt else None,
                  "imported_at": minutes(timestamp(receipt["recorded_at"])) if receipt else None}
        if not self.dry_run:
            response = self.client.update(page_id, api.encode_properties(result, RESULT_FIELDS),
                                          icon=api.emoji_icon("⚠️" if error else "✅"))
            try:
                returned_id, properties = api.page_details(response, self.destination)
                if returned_id != page_id or source_of(properties) != source_id or not has_result(properties, result):
                    raise ValueError
            except INVALID_PROPERTY:
                raise api.NotionError("NOTION_ACK_UNCONFIRMED", "Inbox result could not be confirmed") from None
        return {"page_id": page_id, "source_id": source_id, **result}

    def process(self, page_id, source_id, properties):
        try:
            if read_value(properties, "command_type") == api.PROMOTE_COMMAND and not self.approval.auto_promote:
                return self.mark(page_id, source_id, error="local_rejected")
            row = decode(properties)
        except INVALID_PROPERTY:
            return self.mark(page_id, source_id, error="invalid_row")
        try:
            if row["command_type"] == api.PROMOTE_COMMAND:
                return self.promote(page_id, row)
            return self.import_activity(page_id, row)
        except ContractError as exc:
            error = {"CONFLICT": "conflict", "ROUTE_UNAVAILABLE": "route_unavailable",
                     "LOCAL_REJECTED": "local_rejected", "VALIDATION_ERROR": "local_rejected"}.get(exc.code)
            if not error:
                raise
            return self.mark(page_id, source_id, error=error)

    def import_activity(self, page_id, row):
        source_id = row["source_id"]
        route = self.approval.routes.get(row["route_key"])
        if route is None:
            return self.mark(page_id, source_id, error="route_unavailable")
        try:
            command = command_for(row, route)
        except INVALID_PROPERTY:
            return self.mark(page_id, source_id, error="invalid_row")

        def guard(conn, *, replay):
            admit(conn, command, route, self.scope, replay=replay)
            if not replay and row["focus_ref"] is not None:
                manifest = self.load_plan() if self.load_plan else None
                planning.validate_inbox_link(manifest, row["focus_ref"], row["occurred_at"], row["confirmed_at"])

        if self.dry_run:
            receipt = preview(self.path, command, guard)
        else:
            receipt = service.submit(self.path, command, admit=guard)
        if receipt is None:
            return {"page_id": page_id, "source_id": source_id, "status": "would_import"}
        return self.mark(page_id, source_id, receipt=receipt)

    def run(self):
        rows = []
        report = {"dry_run": self.dry_run, "complete": False, "rows": rows, "error": None}
        page_id, source_id = None, None
        marked_duplicates = set()
        duplicate_result = {"status": api.REVIEW, "command_id": None, "imported_at": None,
                            "error_code": "duplicate_source_id"}
        try:
            api.validate_schema(self.client, api.INBOX, self.destination, auto_promote=self.approval.auto_promote)
            staged = sorted(api.pages(self.client, self.destination, staged=True), key=sort_key)
            # Look up each logical ID across all states, including already imported pages.
            for page_id, properties in staged:
                source_id = source_of(properties)
                if read_value(properties, "status") != api.STAGED:
                    raise api.NotionError("NOTION_QUERY_INCOMPLETE", "Inbox query returned a page outside its filter")
                if source_id is None:
                    rows.append(self.mark(page_id, None, error="invalid_row"))
                    continue
                matches = dict(api.pages(self.client, self.destination, source_id))
                if (page_id not in matches or any(source_of(item) != source_id for item in matches.values())
                        or read_value(matches[page_id], "status") != api.STAGED):
                    raise api.NotionError("NOTION_QUERY_INCOMPLETE", "Inbox lookup did not confirm the staged page")
                if len(matches) == 1:
                    rows.append(self.process(page_id, source_id, matches[page_id]))
                    continue
                # Preserve successful pages and process other staged pages in their own turn.
                targets = [other_id for other_id, item in matches.items()
                           if other_id not in marked_duplicates and read_value(item, "status") != api.IMPORTED
                           and (other_id == page_id or (read_value(item, "status") != api.STAGED
                                                        and not has_result(item, duplicate_result)))]
                for page_id in targets:
                    rows.append(self.mark(page_id, source_id, error="duplicate_source_id"))
                    marked_duplicates.add(page_id)
            report["complete"] = True
        except ContractError as exc:
            report["error"] = {"code": exc.code, "page_id": page_id, "source_id": source_id}
        except (sqlite3.Error, OSError) as exc:
            report["error"] = {"code": storage_error(exc), "page_id": page_id, "source_id": source_id}
        except INVALID_PROPERTY:
            report["error"] = {"code": "NOTION_RESPONSE", "page_id": page_id, "source_id": source_id}
        return report
