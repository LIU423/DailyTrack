"""The shared Notion HTTP and property boundary."""

import http.client
import json
import re
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID, uuid4

from .contracts import ContractError
from .projection import COMPLETION_FIELDS, EVIDENCE_FIELDS, MODULES, ROW_TYPES, SUMMARY, exact_minutes

API_VERSION = "2026-03-11"
INBOX = "Inbox"
PROMOTE_COMMAND = "module.promote"
FOCUS_PROPERTIES = {"focus_ref": "rich_text"}
PROMOTE_PROPERTIES = {"parent_route_key": "rich_text", "migrate_source_ids": "rich_text"}
STAGED, IMPORTED, REVIEW = "待入库", "已入库", "需核对"
INBOX_ERRORS = {"invalid_row", "route_unavailable", "duplicate_source_id", "conflict", "local_rejected"}
SELECT_COMMON = {"source_system": {"local_sqlite"}, "sync_status": {"published"}}
SELECTS = {
    MODULES: {**SELECT_COMMON, "entity_type": {"module"}, "module_state": {"active", "disabled", "archived"},
              "evidence_status": {"not_applicable"}},
    SUMMARY: {**SELECT_COMMON, "entity_type": {"daily_summary"}, "closed_duration_status": {"data", "no_data"}},
    INBOX: {"command_type": {"activity.record"}, "occurrence_basis": {"reported", "date_convention", "unknown"},
            "completion_status": {"complete", "partial", "incomplete", "unknown"}, "evidence_status": {"unverified", "confirmed"},
            "status": {STAGED, IMPORTED, REVIEW}, "error_code": INBOX_ERRORS},
}
COMMON = {"title": "title", "source_id": "rich_text", "schema_version": "number",
          "snapshot_id": "rich_text", "generated_at": "date"}
PROPERTIES = {
    MODULES: {**COMMON, **dict.fromkeys(SELECTS[MODULES], "select"),
              "parent_source_id": "rich_text", "parent": "relation"},
    SUMMARY: {**COMMON, **dict.fromkeys(SELECTS[SUMMARY], "select"), "timezone": "rich_text",
              "window_start": "date", "as_of": "date", "window_days": "number",
              **dict.fromkeys((*COMPLETION_FIELDS.values(), *EVIDENCE_FIELDS.values(),
                               "activity_count", "closed_minutes"), "number")},
    INBOX: {"title": "title", "schema_version": "number", "source_id": "rich_text", "route_key": "rich_text",
            "issued_at": "date", "occurred_at": "rich_text", "confirmed_at": "date",
            "command_id": "rich_text", "imported_at": "date", **dict.fromkeys(SELECTS[INBOX], "select")},
}


class NotionError(ContractError):
    def __init__(self, code, message, *, rejected=False, source_id=None):
        super().__init__(code, message)
        self.rejected = rejected
        self.source_id = source_id


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def emoji_icon(emoji):
    return {"type": "emoji", "emoji": emoji}


def file_upload_object(file_upload_id):
    return {"type": "file_upload", "file_upload": {"id": file_upload_id}}


class NotionClient:
    def __init__(self, token):
        if not token or re.search(r"\s", token):
            raise ContractError("VALIDATION_ERROR", "Set NOTION_TOKEN in the local environment")
        self.token = token
        self.opener = build_opener(NoRedirect())
        self.next_request = 0.0

    def request_raw(self, method, path, data=None, content_type="application/json", *, timeout=20):
        try:
            # Notion allows an average of three requests per second.
            sleep(max(0, self.next_request - monotonic()))
            self.next_request = monotonic() + 0.36
            headers = {"Authorization": f"Bearer {self.token}", "Notion-Version": API_VERSION}
            if content_type is not None:
                headers["Content-Type"] = content_type
            req = Request("https://api.notion.com/v1/" + path, data, headers, method=method)
            with self.opener.open(req, timeout=timeout) as response:
                result = json.load(response)
            if not isinstance(result, dict):
                raise ValueError("Notion response must be an object")
            return result
        except HTTPError as exc:
            status = exc.code
            exc.close()
            code = ("NOTION_ACCESS" if status in (401, 403, 404) else
                    "NOTION_RATE_LIMIT" if status == 429 else "NOTION_HTTP")
            raise NotionError(code, f"Notion returned HTTP {status}",
                              rejected=status in (400, 401, 403, 404, 422, 429)) from None
        except (URLError, OSError, http.client.HTTPException, ValueError):
            raise NotionError("NOTION_RESPONSE", "Notion request did not return a usable response") from None

    def request(self, method, path, body=None):
        data = json.dumps(body, allow_nan=False).encode("utf-8") if body is not None else None
        return self.request_raw(method, path, data, "application/json")

    def upload_file(self, filename, content_type, data):
        created = self.request("POST", "file_uploads", {
            "mode": "single_part", "filename": filename, "content_type": content_type,
        })
        try:
            upload_id = str(UUID(created["id"]))
        except (KeyError, TypeError, ValueError):
            raise NotionError("NOTION_RESPONSE", "Notion file upload did not return an ID") from None
        boundary = "----DailyTrackBoundary" + uuid4().hex
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")
        sent = self.request_raw(
            "POST", f"file_uploads/{upload_id}/send", body,
            f"multipart/form-data; boundary={boundary}", timeout=40,
        )
        if sent.get("status") != "uploaded":
            raise NotionError("NOTION_RESPONSE", "Notion file upload did not complete")
        return upload_id

    def schema(self, data_source_id):
        return self.request("GET", f"data_sources/{data_source_id}")

    def page(self, page_id):
        return self.request("GET", f"pages/{page_id}")

    def query(self, data_source_id, *, source_id=None, cursor=None, staged=False):
        body = {"page_size": 100}
        if source_id is not None:
            body["filter"] = {"property": "source_id", "rich_text": {"equals": source_id}}
        elif staged:
            body["filter"] = {"property": "status", "select": {"equals": STAGED}}
        if cursor is not None:
            body["start_cursor"] = cursor
        return self.request("POST", f"data_sources/{data_source_id}/query", body)

    def create(self, data_source_id, properties, *, icon=None):
        body = {"parent": {"type": "data_source_id", "data_source_id": data_source_id}, "properties": properties}
        if icon is not None:
            body["icon"] = icon
        self.request("POST", "pages", body)

    def update(self, page_id, properties=None, *, icon=None, cover=None, clear_cover=False):
        body = {}
        if properties is not None:
            body["properties"] = properties
        if icon is not None:
            body["icon"] = icon
        if clear_cover:
            body["cover"] = None
        elif cover is not None:
            body["cover"] = cover
        return self.request("PATCH", f"pages/{page_id}", body)

    def block_children(self, block_id, *, cursor=None):
        path = f"blocks/{block_id}/children?page_size=100"
        if cursor is not None:
            path += f"&start_cursor={cursor}"
        return self.request("GET", path)

    def append_children(self, block_id, children, *, position=None):
        body = {"children": children}
        if position is not None:
            body["position"] = position
        return self.request("PATCH", f"blocks/{block_id}/children", body)

    def update_block(self, block_id, payload):
        return self.request("PATCH", f"blocks/{block_id}", payload)

    def delete_block(self, block_id):
        return self.request("DELETE", f"blocks/{block_id}")

    def create_view(self, payload):
        return self.request("POST", "views", payload)

    def update_data_source(self, data_source_id, properties):
        return self.request("PATCH", f"data_sources/{data_source_id}", {"properties": properties})

    def create_database(self, payload):
        return self.request("POST", "databases", payload)


def validate_schema(client, table, data_source_id, *, auto_promote=False):
    try:
        schema = client.schema(data_source_id)
        properties = schema["properties"]
        if schema["object"] != "data_source" or str(UUID(schema["id"])) != data_source_id:
            raise ValueError
        if sum(prop.get("type") == "title" for prop in properties.values()) != 1:
            raise ValueError
        kinds = PROPERTIES[table]
        if table == INBOX and auto_promote:
            kinds = {**kinds, **PROMOTE_PROPERTIES}
        for key, kind in kinds.items():
            if properties[key]["type"] != kind:
                raise ValueError
        for key, required in SELECTS[table].items():
            actual = {option["name"] for option in properties[key]["select"]["options"]}
            if table == INBOX and key == "command_type":
                upgraded = required | {PROMOTE_COMMAND}
                valid = upgraded <= actual if auto_promote else actual in (required, upgraded)
            else:
                valid = actual == required
            if not valid:
                raise ValueError
        if table == MODULES:
            relation = properties["parent"]["relation"]
            if relation["type"] != "single_property" or str(UUID(relation["data_source_id"])) != data_source_id:
                raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError):
        raise NotionError("NOTION_SCHEMA", f"Incompatible Notion schema for {table}") from None


def upgrade_inbox_schema(client, data_source_id, *, planning=False):
    schema = client.schema(data_source_id)
    try:
        if schema["object"] != "data_source" or str(UUID(schema["id"])) != data_source_id:
            raise ValueError
        properties = schema["properties"]
        command = properties["command_type"]
        if command["type"] != "select":
            raise ValueError
        options = command["select"]["options"]
        names = {option["name"] for option in options}
        if not SELECTS[INBOX]["command_type"] <= names:
            raise ValueError
        updates = {}
        if PROMOTE_COMMAND not in names:
            updates["command_type"] = {"select": {"options": [*options, {"name": PROMOTE_COMMAND}]}}
        for key, kind in {**PROMOTE_PROPERTIES, **(FOCUS_PROPERTIES if planning else {})}.items():
            if key not in properties:
                updates[key] = {kind: {}}
            elif properties[key]["type"] != kind:
                raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError):
        raise NotionError("NOTION_SCHEMA", f"Incompatible Notion schema for {INBOX}") from None
    if updates:
        client.update_data_source(data_source_id, updates)
    validate_schema(client, INBOX, data_source_id, auto_promote=True)
    if planning and client.schema(data_source_id)["properties"].get("focus_ref", {}).get("type") != "rich_text":
        raise NotionError("NOTION_SCHEMA", "Could not verify Inbox focus_ref")


def validate_page(client, page_id):
    try:
        page = client.page(page_id)
        if (page["object"] != "page" or str(UUID(page["id"])) != page_id
                or page.get("in_trash") or page.get("is_archived") or page.get("archived")):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError):
        raise NotionError("NOTION_SCHEMA", "Incompatible Notion dashboard page") from None


def list_blocks(client, block_id, *, details=False):
    cursor, seen, block_ids = None, set(), set()
    while True:
        try:
            response = client.block_children(block_id, cursor=cursor)
            rows, more = response["results"], response["has_more"]
            if (not isinstance(rows, list) or type(more) is not bool
                    or response.get("request_status", {}).get("type") == "incomplete"):
                raise ValueError
            for block in rows:
                bid = str(UUID(block["id"]))
                btype = block["type"]
                if not isinstance(btype, str) or bid in block_ids:
                    raise ValueError
                block_ids.add(bid)
                if not (block.get("in_trash") or block.get("archived")):
                    yield block if details else (bid, btype)
            if not more:
                if response.get("next_cursor") is not None:
                    raise ValueError
                return
            cursor = response["next_cursor"]
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise ValueError
            seen.add(cursor)
        except (AttributeError, KeyError, TypeError, ValueError):
            raise NotionError("NOTION_QUERY_INCOMPLETE", "Notion block listing did not complete") from None


def created_block_ids(response, expected_types, *, existing_ids=()):
    try:
        rows = response["results"]
        if not isinstance(rows, list) or len(rows) < len(expected_types):
            raise ValueError
        created = rows[:len(expected_types)]
        ids = []
        seen = set(existing_ids)
        for block, expected_type in zip(created, expected_types, strict=True):
            bid = str(UUID(block["id"]))
            if block.get("type") != expected_type or bid in seen:
                raise ValueError
            seen.add(bid)
            ids.append(bid)
        return ids
    except (AttributeError, KeyError, TypeError, ValueError):
        raise NotionError("NOTION_RESPONSE", "Notion block creation response was incomplete") from None


def page_details(page, data_source_id):
    page_id = str(UUID(page["id"]))
    parent = page["parent"]
    if (page["object"] != "page" or parent["type"] != "data_source_id"
            or str(UUID(parent["data_source_id"])) != data_source_id
            or page.get("in_trash") or page.get("is_archived") or page.get("archived")):
        raise ValueError
    return page_id, page["properties"]


def pages(client, data_source_id, source_id=None, *, staged=False):
    cursor, seen, page_ids = None, set(), set()
    filters = {"staged": True} if staged else {"source_id": source_id}
    while True:
        try:
            response = client.query(data_source_id, cursor=cursor, **filters)
            rows, more = response["results"], response["has_more"]
            status = response.get("request_status") or {}
            if not isinstance(rows, list) or type(more) is not bool or status.get("type") == "incomplete":
                raise ValueError
            for page in rows:
                page_id, properties = page_details(page, data_source_id)
                if page_id in page_ids:
                    raise ValueError
                page_ids.add(page_id)
                yield page_id, properties
            if not more:
                if response.get("next_cursor") is not None:
                    raise ValueError
                return
            cursor = response["next_cursor"]
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise ValueError
            seen.add(cursor)
        except (AttributeError, KeyError, TypeError, ValueError):
            raise NotionError("NOTION_QUERY_INCOMPLETE", "Notion query did not confirm a complete set of pages") from None


def encode_properties(row, kinds):
    properties = {}
    for key, value in row.items():
        kind = kinds[key]
        if kind in ("title", "rich_text"):
            value = [] if value is None else [{"type": "text", "text": {"content": value}}]
        elif kind == "select":
            value = None if value is None else {"name": value}
        elif kind == "date":
            value = None if value is None else {"start": value}
        elif kind == "relation":
            value = [{"id": page_id} for page_id in value]
        properties[key] = {kind: value}
    return properties


def encode(table, row):
    kinds = PROPERTIES[table]
    return encode_properties({key: row[key] for key in kinds}, kinds)


def value_of(properties, key, kind):
    prop = properties[key]
    if prop["type"] != kind or prop.get("has_more", False):
        raise ValueError
    value = prop[kind]
    if kind in ("title", "rich_text"):
        if not isinstance(value, list):
            raise ValueError
        strings = []
        for part in value:
            if part["type"] != "text" or part["text"].get("link") is not None or part.get("href") is not None:
                raise ValueError
            strings.append(part["text"]["content"])
        return "".join(strings) or None
    if kind == "select":
        return None if value is None else value["name"]
    if kind == "date":
        if value is None:
            return None
        if value.get("end") is not None or value.get("time_zone") is not None:
            raise ValueError
        return exact_minutes(value["start"])
    if kind == "relation":
        if not isinstance(value, list):
            raise ValueError
        return [str(UUID(item["id"])) for item in value]
    # Notion number properties may be decoded as floating-point values.
    if key != "closed_minutes" and type(value) is float and value.is_integer():
        return int(value)
    return value


def row_source(properties):
    try:
        return value_of(properties, "source_id", "rich_text")
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def owned(table, properties):
    try:
        return (value_of(properties, "entity_type", "select") ==
                ("module" if table == MODULES else "daily_summary")
                and value_of(properties, "source_system", "select") == "local_sqlite"
                and type(value_of(properties, "schema_version", "number")) is int
                and value_of(properties, "schema_version", "number") == 1)
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def decode(table, properties):
    try:
        row = {key: value_of(properties, key, kind) for key, kind in PROPERTIES[table].items()}
        row = ROW_TYPES[table].model_validate(row).model_dump()
        if table == MODULES and bool(row["parent"]) != bool(row["parent_source_id"]):
            return None
        return row
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError, ContractError):
        return None
