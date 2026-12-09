"""Local first-run setup. This module does not call Notion or install a task."""
import json
import sys
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import dashboard, notion_dashboard, projection, service, storage
from .contracts import ContractError, parse


def _uuid(value):
    return str(UUID(value.strip()))


def _ask(prompt):
    try:
        print(prompt, end="", file=sys.stderr, flush=True)
        return input().strip()
    except (EOFError, KeyboardInterrupt):
        raise ContractError("VALIDATION_ERROR", "Setup canceled") from None


def _choose(items, prompt):
    if len(items) == 1:
        return items[0]
    for index, item in enumerate(items, 1):
        print(f"{index}. {item['name']}", file=sys.stderr)
    answer = _ask(prompt)
    if not answer.isascii() or not answer.isdecimal() or not 1 <= int(answer) <= len(items):
        raise ContractError("VALIDATION_ERROR", "Choose one of the listed numbers")
    return items[int(answer) - 1]


def _starter(db, name):
    def submit(command_type, payload):
        return service.submit(db, parse(json.dumps({
            "schema_version": 1, "command_id": str(uuid4()), "command_type": command_type,
            "issued_at": service.now(),
            "provenance": {"channel": "cli", "client_id": "setup", "actor": "user"},
            "payload": payload,
        }, ensure_ascii=False)))["result"]

    mid = submit("module.create", {"name": name, "parent_id": None})["id"]
    submit("module.configure", {"module_id": mid, "config": {
        "schema_version": 1, "event_types": [{
            "id": str(uuid4()), "name": name,
            "fields": [{"name": "note", "value_type": "text", "required": False}],
        }], "metrics": [],
    }})
    return mid


def run(args, default_db):
    root = Path(args.data_dir).expanduser().resolve() if args.data_dir else default_db.parent
    source_checkout = Path(__file__).resolve().parents[2]
    if (source_checkout / ".git").exists() and root.is_relative_to(source_checkout):
        raise ContractError("VALIDATION_ERROR", "Choose a data directory outside the repository")
    try:
        ZoneInfo(args.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ContractError("VALIDATION_ERROR", "Choose a valid IANA time zone") from None

    db = root / "life-os.sqlite3"
    config_path = root / "notion.local.json"
    prompts = root / "prompts"
    starter_templates = ("project", "morning", "evening", "friday")
    is_new = not db.exists()
    if args.notion:
        for artifact in (config_path, *(prompts / f"{name}.md" for name in starter_templates)):
            if artifact.exists():
                raise ContractError("CONFLICT", "Setup will not replace existing Notion config or prompts")
        ids = {}
        for key, title in (("data_source_id", "Inbox"), ("modules_data_source_id", "Modules"),
                           ("summary_data_source_id", "Daily Summary")):
            ids[key] = _uuid(_ask(f"{title} data source ID: "))
        if len(set(ids.values())) != len(ids):
            raise ContractError("VALIDATION_ERROR", "The three Notion data sources must be distinct")
        if is_new or not service.list_modules(db)["result"]:
            starter_name = _ask("Name for your first module: ")
            if not 1 <= len(starter_name) <= 60:
                raise ContractError("VALIDATION_ERROR", "Use a non-empty module name up to 60 characters")
        else:
            starter_name = None
        alias = _ask("Non-sensitive name shown in Notion (do not include personal details): ")
        if not 1 <= len(alias) <= 60:
            raise ContractError("VALIDATION_ERROR", "Use a non-empty Notion alias up to 60 characters")

    root.mkdir(parents=True, exist_ok=True)
    if is_new:
        storage.initialize(db)
    if args.notion:
        if starter_name:
            mid = _starter(db, starter_name)
        else:
            eligible = [m for m in service.list_modules(db)["result"] if m["config_revision"] > 0]
            eligible = [m for m in eligible if service.config_history(db, m["id"])["result"][-1]["config"]["event_types"]]
            if not eligible:
                raise ContractError("NOT_FOUND", "No active module has a configured activity type")
            selected = _choose(eligible, "Module number: ")
            mid = selected["id"]
        revision = service.config_history(db, mid)["result"][-1]
        event = _choose(revision["config"]["event_types"], "Activity type number: ")
        config = projection.Config.model_validate({
            "scope": {
                "timezone": args.timezone, "summary_approved": False, "summary_module_ids": [mid],
                "directory": {mid: {"source_id": f"module:{uuid4()}", "alias": alias}},
                "sensitive_branch_ids": [], "sensitive_history_ids": [],
            },
            "live_enabled": False,
            "destination": {k: v for k, v in ids.items() if k != "data_source_id"},
            "inbox": {"data_source_id": ids["data_source_id"], "routes": {
                "first": {"module_id": mid, "event_type_id": event["id"], "definition_revision": revision["revision"],
                          "confirmer_alias": "User", "timezone": args.timezone, "enabled": True, "label": alias},
            }},
        })
        texts = {key: notion_dashboard.build_prompt(db, config, template=key)["prompt"]
                 for key in starter_templates}
        prompts.mkdir(exist_ok=True)
        with config_path.open("x", encoding="utf-8") as config_file:
            config_file.write(config.model_dump_json(indent=2) + "\n")
        for key, prompt in texts.items():
            with (prompts / f"{key}.md").open("x", encoding="utf-8") as prompt_file:
                prompt_file.write(prompt)
    report = root / "dailytrack.html"
    if not report.exists():
        dashboard.write_report(db, report, timezone_name=args.timezone, as_of=None)
    return {"schema_version": 1, "status": "ok", "result": {
        "database": str(db), "report": str(report),
        **({"notion_config": str(config_path), "prompts": str(prompts), "live_enabled": False} if args.notion else {}),
    }}
