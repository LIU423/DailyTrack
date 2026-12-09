import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import ValidationError

from . import (__version__, analytics, dashboard, exchange, notion, notion_api,
               notion_dashboard, planning, projection, service, storage)
from .contracts import ContractError, load_json, parse


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ContractError("VALIDATION_ERROR", message)


def parser():
    p = Parser(prog="life-os")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--json", action="store_true", help="machine-readable output")
    sub = p.add_subparsers(dest="action", required=True, parser_class=Parser)
    setup = sub.add_parser("setup", help="initialize local data and optionally prepare a Notion connection")
    setup.add_argument("--data-dir", help="data directory outside the repository")
    setup.add_argument("--timezone", default=os.environ.get("LIFE_OS_TIMEZONE", "Asia/Shanghai"))
    setup.add_argument("--notion", action="store_true", help="guide creation of a local config and read-only prompts")
    db = sub.add_parser("db")
    db.add_subparsers(dest="operation", required=True, parser_class=Parser).add_parser("init")
    module = sub.add_parser("module")
    actions = module.add_subparsers(dest="operation", required=True, parser_class=Parser)
    create = actions.add_parser("create")
    create.add_argument("name")
    create.add_argument("--parent-id")
    listing = actions.add_parser("list")
    listing.add_argument("--include-inactive", action="store_true")
    rename = actions.add_parser("rename")
    rename.add_argument("module_id")
    rename.add_argument("name")
    move = actions.add_parser("move")
    move.add_argument("module_id")
    target = move.add_mutually_exclusive_group(required=True)
    target.add_argument("--parent-id")
    target.add_argument("--root", action="store_true")
    for operation in ("disable", "enable", "archive", "restore", "config-history"):
        action = actions.add_parser(operation)
        action.add_argument("module_id")
    configure = actions.add_parser("configure")
    configure.add_argument("module_id")
    configure.add_argument("file", help="UTF-8 configuration JSON file, or - for stdin")
    for kind, id_flag in (("activity", "--event-id"), ("metric", "--observation-id")):
        records = sub.add_parser(kind)
        listing = records.add_subparsers(dest="operation", required=True, parser_class=Parser).add_parser("list")
        listing.add_argument("--module-id")
        listing.add_argument("--definition-id")
        listing.add_argument(id_flag, dest="record_id")
        listing.add_argument("--history", action="store_true")
    command = sub.add_parser("submit")
    command.add_argument("file", help="UTF-8 JSON command file, or - for stdin")
    for kind in ("task", "milestone", "session", "outcome"):
        records = sub.add_parser(kind)
        listing = records.add_subparsers(dest="operation", required=True, parser_class=Parser).add_parser("list")
        listing.add_argument("--module-id")
        listing.add_argument("--" + kind + "-id", dest="record_id")
        listing.add_argument("--history", action="store_true")
    exchange_parser = sub.add_parser("exchange")
    operations = exchange_parser.add_subparsers(dest="operation", required=True, parser_class=Parser)
    export = operations.add_parser("export")
    export.add_argument("destination")
    export.add_argument("--module-id")
    export.add_argument("--subtree", action="store_true")
    export.add_argument("--replace", action="store_true")
    importing = operations.add_parser("import")
    importing.add_argument("source")
    importing.add_argument("--dry-run", action="store_true")
    reports = sub.add_parser("analytics")
    report = reports.add_subparsers(dest="operation", required=True, parser_class=Parser).add_parser("report")
    report.add_argument("--days", type=int, choices=(7, 30), default=7)
    report.add_argument("--timezone", default=os.environ.get("LIFE_OS_TIMEZONE", "Asia/Shanghai"))
    report.add_argument("--as-of")
    report.add_argument("--module-id")
    report.add_argument("--subtree", action="store_true")
    report.add_argument("--evidence", action="append", choices=analytics.EVIDENCE)
    reports = sub.add_parser("report", help="generate a local report")
    html = reports.add_subparsers(dest="operation", required=True, parser_class=Parser).add_parser("html")
    html.add_argument("destination", help="new .html file in an existing directory")
    html.add_argument("--timezone", default=os.environ.get("LIFE_OS_TIMEZONE", "Asia/Shanghai"))
    html.add_argument("--as-of")
    html.add_argument("--config", help="optional local Notion config JSON for module schedule display")
    planning_parser = sub.add_parser("planning", help="preview local day plans and explicit focus evidence")
    planning_actions = planning_parser.add_subparsers(dest="operation", required=True, parser_class=Parser)
    preview = planning_actions.add_parser("preview", help="read a v1 plan manifest and the local fact store")
    preview.add_argument("--plan", help="UTF-8 planning manifest; omit for an unavailable planning fragment")
    preview.add_argument("--date", help="reporting date in YYYY-MM-DD")
    preview.add_argument("--as-of", help="source cutoff with an explicit UTC offset")
    apply = planning_actions.add_parser("apply", help="atomically apply an approved v1 manifest candidate")
    apply.add_argument("--plan", required=True, help="existing locally managed UTF-8 manifest")
    apply.add_argument("--candidate", required=True, help="approved replacement UTF-8 manifest")
    notion_parser = sub.add_parser("notion", help="import Inbox activities or manage the outbound projection")
    operations = notion_parser.add_subparsers(dest="operation", required=True, parser_class=Parser)
    push = operations.add_parser("push")
    push.add_argument("--config", required=True, help="local projection approval JSON")
    push.add_argument("--as-of")
    push.add_argument("--dry-run", action="store_true")
    reconcile = operations.add_parser("reconcile")
    reconcile.add_argument("--config", required=True, help="local projection approval JSON")
    pull = operations.add_parser("pull", help="import approved Inbox activities")
    pull.add_argument("--config", required=True, help="local Notion approval JSON")
    pull.add_argument("--dry-run", action="store_true", help="validate Inbox and SQLite without writing")
    upgrade = operations.add_parser("upgrade-inbox", help="add module promotion support to the approved Notion Inbox")
    upgrade.add_argument("--config", required=True, help="local Notion approval JSON")
    sync = operations.add_parser("sync", help="pull Inbox, publish projection and optionally write local HTML")
    sync.add_argument("--config", required=True, help="local Notion approval JSON")
    sync.add_argument("--as-of")
    sync.add_argument("--html", metavar="DESTINATION", help="new local .html file in an existing directory")
    prompt = operations.add_parser("prompt", help="generate a sanitized ChatGPT / Notion MCP workflow template")
    prompt.add_argument("--config", required=True, help="local Notion approval JSON")
    prompt.add_argument("--template", choices=notion_dashboard.WORKFLOW_TEMPLATES, default="project")
    prompt.add_argument("--enable-writes", action="store_true", help="include write instructions in project, evening or planning")
    prompt.add_argument("--output", metavar="FILE", help="save to a new UTF-8 file instead of printing the prompt")
    return p


def write_prompt_file(file, content):
    destination = Path(file).expanduser().absolute()
    try:
        stream = destination.open("x", encoding="utf-8", newline="\n")
    except FileExistsError as exc:
        raise ContractError("CONFLICT", "Prompt output already exists; choose a new file") from exc
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise ContractError("NOT_FOUND", "Prompt output directory does not exist") from exc
    try:
        with stream:
            stream.write(content)
    except (OSError, UnicodeError):
        try:
            destination.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return str(destination)


def notion_command(path, args):
    config_path = Path(args.config).expanduser().resolve()
    config = projection.Config.model_validate(load_json(config_path.read_text(encoding="utf-8")))
    if args.operation == "prompt":
        result = notion_dashboard.build_prompt(path, config, template=args.template, enable_writes=args.enable_writes,
                                               config_path=config_path)
        if args.output is not None:
            result = {"destination": write_prompt_file(args.output, result["prompt"])}
    elif args.operation == "push" and args.dry_run:
        adapter = notion.Adapter(path, config, config_path=config_path)
        cutoff = service.now() if args.as_of is None else args.as_of
        batch = adapter.export_projection(config.scope, cutoff)
        preview = batch.preview()
        result = {"dry_run": True, "summary_status": "preview" if preview[projection.SUMMARY] else "paused",
                  "records": preview, "daily_7d": batch.daily_preview()}
        if config.destination and config.destination.dashboard_page_id:
            if config.destination.widget_embed_url:
                rendered = notion_dashboard.render_embed_dashboard_blocks(
                    batch, config.destination.widget_embed_url, timezone_name=config.scope.timezone)
            else:
                rendered = notion_dashboard.render_dashboard_blocks(batch, timezone_name=config.scope.timezone)
            result["dashboard"] = {"page_id": config.destination.dashboard_page_id, **rendered}
        if config.destination and config.destination.widget_state_page_id:
            snapshot, planning_status = adapter.widget_snapshot(batch, planning_as_of=cutoff)
            result["widget_snapshot"] = {"page_id": config.destination.widget_state_page_id, "snapshot": snapshot}
            if config.planning_manifest is not None:
                result["planning_status"] = planning_status
    elif args.operation == "upgrade-inbox":
        if not config.live_enabled or config.inbox is None:
            raise ContractError("NOTION_DISABLED", "Enable an approved Notion Inbox in the local configuration")
        client = notion_api.NotionClient(os.environ.get("NOTION_TOKEN"))
        notion_api.upgrade_inbox_schema(client, config.inbox.data_source_id,
                                      planning=config.planning_manifest is not None)
        result = {"complete": True, "inbox_data_source_id": config.inbox.data_source_id}
    else:
        if not config.live_enabled or (args.operation != "pull" and config.destination is None):
            raise ContractError("NOTION_DISABLED", "Enable an approved Notion destination in the local configuration")
        if args.operation in ("pull", "sync") and config.inbox is None:
            raise ContractError("NOTION_DISABLED", "Enable an approved Notion Inbox in the local configuration")
        adapter = notion.Adapter(path, config, client=notion_api.NotionClient(os.environ.get("NOTION_TOKEN")),
                                 state_path=config_path.with_name(config_path.name + ".state.local.json"),
                                 config_path=config_path)
        if args.operation == "push":
            result = adapter.push(args.as_of)
        elif args.operation == "reconcile":
            result = adapter.reconcile()
        elif args.operation == "pull":
            result = adapter.import_staged_changes(dry_run=args.dry_run)
        else:
            result = adapter.sync(args.as_of, html=args.html)
    return {"schema_version": 1, "status": "ok" if result.get("complete", True) else "error", "result": result}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    json_mode = "--json" in sys.argv[1:]
    command_id = None
    try:
        args = parser().parse_args()
        path = (Path(os.environ.get("LIFE_OS_DATA_DIR", str(Path.home() / ".personal-life-os"))).expanduser() / "life-os.sqlite3").resolve()
        if args.action == "setup":
            from . import setup_wizard
            result = setup_wizard.run(args, path)
        elif args.action == "db":
            print(f"Database: {path}", file=sys.stderr)
            storage.initialize(path)
            result = {"schema_version": 1, "status": "ok", "result": {"database": str(path)}}
        elif args.action == "submit":
            raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
            parsed = parse(raw)
            command_id = str(parsed.command_id)
            result = service.submit(path, parsed)
        elif args.action == "analytics":
            result = analytics.report(path, days=args.days, timezone_name=args.timezone, as_of=args.as_of,
                                      module_id=args.module_id, subtree=args.subtree, evidence=args.evidence)
        elif args.action == "report":
            schedules = None
            if args.config is not None:
                config_path = Path(args.config).expanduser().resolve()
                config = projection.Config.model_validate(load_json(config_path.read_text(encoding="utf-8")))
                schedules = projection.extract_schedules(config)
            result = dashboard.write_report(path, args.destination, timezone_name=args.timezone,
                                            as_of=args.as_of, schedules=schedules)
        elif args.action == "planning":
            if args.operation == "apply":
                destination = Path(args.plan).resolve()
                current, replacement = planning.apply_manifest(destination, Path(args.candidate))
                if replacement != current:
                    notion.atomic_write(destination, (replacement.model_dump_json(indent=2) + "\n").encode("utf-8"))
                detail = {"changed": replacement != current}
            else:
                manifest = planning.load_manifest(Path(args.plan).read_text(encoding="utf-8")) if args.plan else None
                detail = planning.preview(path, manifest, day=args.date, as_of=args.as_of)
            result = {"schema_version": 1, "status": "ok", "result": detail}
        elif args.action == "notion":
            result = notion_command(path, args)
        elif args.action == "exchange":
            if args.operation == "export":
                result = exchange.export_bundle(path, args.destination,
                         module_id=str(UUID(args.module_id)) if args.module_id else None,
                         subtree=args.subtree, replace=args.replace)
            else:
                result = exchange.import_bundle(path, args.source, dry_run=args.dry_run)
        elif args.action in ("activity", "metric"):
            filters = {key: str(UUID(getattr(args, key)))
                       for key in ("module_id", "definition_id", "record_id") if getattr(args, key) is not None}
            result = service.list_records(path, args.action, history=args.history, **filters)
        elif args.action in ("task", "milestone", "session", "outcome"):
            filters = {key: str(UUID(getattr(args, key)))
                       for key in ("module_id", "record_id") if getattr(args, key) is not None}
            result = service.list_work_records(path, args.action, history=args.history, **filters)
        elif args.operation == "list":
            result = service.list_modules(path, include_inactive=args.include_inactive)
        elif args.operation == "config-history":
            result = service.config_history(path, str(UUID(args.module_id)))
        else:
            payload = {}
            if args.operation != "create":
                payload["module_id"] = args.module_id
            if args.operation in ("create", "rename"):
                payload["name"] = args.name
            if args.operation in ("create", "move"):
                payload["parent_id"] = args.parent_id
            if args.operation == "configure":
                config_raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
                payload["config"] = load_json(config_raw)
            command = {"schema_version": 1, "command_id": str(uuid4()), "command_type": "module." + args.operation, "issued_at": service.now(), "provenance": {"channel": "cli", "client_id": "life-os", "actor": "user"}, "payload": payload}
            command_id = command["command_id"]
            result = service.submit(path, parse(json.dumps(command, ensure_ascii=False)))
        if args.action == "analytics" and not json_mode:
            print(analytics.human_summary(result["result"]))
        elif args.action == "notion" and args.operation == "prompt" and not json_mode:
            if args.output is None:
                print(result["result"]["prompt"], end="")
            else:
                print(result["result"]["destination"])
        else:
            print(json.dumps(result, ensure_ascii=False) if json_mode else json.dumps(result["result"], ensure_ascii=False, indent=2))
        if args.action == "notion" and result["status"] == "error":
            return 4
        return 3 if args.action == "exchange" and result["result"].get("applicable") is False else 0
    except (ValidationError, ValueError, UnicodeError, OverflowError):
        error = ContractError("VALIDATION_ERROR", "Invalid command input")
    except ContractError as exc:
        error = exc
    except sqlite3.OperationalError as exc:
        busy = getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
        error = ContractError("STORAGE_BUSY" if busy else "STORAGE_ERROR", "Database is busy; retry" if busy else "Database operation failed")
    except (sqlite3.Error, OSError):
        error = ContractError("STORAGE_ERROR", "Storage operation failed")
    code = error.code
    if command_id is None and "raw" in locals():
        try:
            # Only report an unambiguous ID from syntactically valid JSON.
            pairs = json.loads(raw, object_pairs_hook=lambda items: items)
            ids = [value for key, value in pairs if key == "command_id"]
            if len(ids) == 1 and isinstance(ids[0], str):
                command_id = str(UUID(ids[0]))
        except (ValueError, TypeError, AttributeError):
            pass
    response = {"schema_version": 1, "status": "error", "error": {"code": code, "message": error.message, "retryable": code == "STORAGE_BUSY"}}
    if command_id:
        response["command_id"] = command_id
    print(json.dumps(response) if json_mode else f"{code}: {error.message}", file=sys.stdout if json_mode else sys.stderr)
    return 2 if code in ("VALIDATION_ERROR", "UNSUPPORTED_VERSION", "UNKNOWN_COMMAND") else 3 if code in ("NOT_FOUND", "CONFLICT") else 4
