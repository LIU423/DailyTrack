"""Render local M7 summaries as a standalone HTML report."""

from collections import Counter, defaultdict
from datetime import datetime
from html import escape
from importlib.resources import files
import json
from pathlib import Path
from string import Template
from zoneinfo import ZoneInfo

from . import analytics, service
from .contracts import ContractError


PERIODS = (7, 30)
STATES = {"active": "", "disabled": " · 已禁用", "archived": " · 已归档"}
MICROSECONDS_PER_MINUTE = 60_000_000
EVIDENCE_LABELS = {"unknown": "证据未知", "unverified": "未核验", "confirmed": "已确认", "verified": "已核验"}
COMPLETION_LABELS = {"unknown": "未知", "complete": "完成", "partial": "部分", "incomplete": "未做"}
SESSION_LABELS = {"running": "进行中", "paused": "已暂停", "ended": "已结束", "cancelled": "已取消"}


class DashboardTemplate(Template):
    delimiter = "@@"


def minutes_text(microseconds, rounded, *, chart=False):
    if 0 < microseconds < MICROSECONDS_PER_MINUTE:
        return "<1" if chart else "不足 1 分钟"
    return rounded.removesuffix(".00") + ("" if chart else " 分钟")


def duration(sessions, kind):
    if sessions[kind + "_status"] == "no_data":
        return "—"
    return minutes_text(sessions[kind + "_microseconds"], sessions[kind + "_minutes"])


def provisional_note(sessions):
    if sessions["provisional_status"] == "no_data":
        return ""
    return "进行中暂计 " + duration(sessions, "provisional")


def clock_text(value):
    return value.strftime("%H:%M:%S" if value.second or value.microsecond else "%H:%M")


def format_time_label(value, *, date=True, offset=False):
    label = f"{value:%m/%d} " if date else ""
    label += clock_text(value)
    if offset or value.replace(fold=0).utcoffset() != value.replace(fold=1).utcoffset():
        label += f" UTC{value:%z}"
    return label


def build_module_tree(modules, labels):
    """Order modules in pre-order DFS and compute depth & subtree_ids for arbitrary hierarchy expansion."""
    by_id = {m["id"]: m for m in modules}
    children = defaultdict(list)
    roots = []
    for m in modules:
        pid = m.get("parent_id")
        if pid and pid in by_id and pid != m["id"]:
            children[pid].append(m)
        else:
            roots.append(m)

    sort_key = lambda m: (labels[m["id"]], m["id"])
    roots.sort(key=sort_key)
    for pid in children:
        children[pid].sort(key=sort_key)

    ordered = []
    visited = set()

    def dfs(node, depth):
        mid = node["id"]
        if mid in visited:
            return []
        visited.add(mid)
        entry = {
            "id": mid,
            "parent_id": node.get("parent_id") if node.get("parent_id") in by_id else None,
            "name": node["name"],
            "label": labels[mid],
            "effective_state": node["effective_state"],
            "depth": depth,
            "subtree_ids": [mid],
        }
        ordered.append(entry)
        descendants = [mid]
        for child in children.get(mid, ()):
            descendants.extend(dfs(child, depth + 1))
        entry["subtree_ids"] = descendants
        return descendants

    for root in roots:
        dfs(root, 0)
    return ordered


def serialize_window(window, zone):
    start = datetime.fromisoformat(window["start_at"]).astimezone(zone).date()
    end = datetime.fromisoformat(window["as_of_local"]).date()
    start_label = start.isoformat().replace("-", "/")
    end_label = end.strftime("%m/%d") if start.year == end.year else end.isoformat().replace("-", "/")
    return {
        "days": window["days"],
        "start_at": window["start_at"],
        "end_at": window["end_at"],
        "start_label": start_label,
        "end_label": end_label,
        "timezone_warning": zone is None,
    }


def serialize_session_record(record, labels, zone, days):
    intervals = []
    totals = {}
    dates = set()
    for left, right, is_open in record["intervals"]:
        totals[is_open] = totals.get(is_open, 0) + analytics.microseconds(right - left)
        left_z, right_z = left.astimezone(zone), right.astimezone(zone)
        dates.update(date for date, start, end in days
                     if max(left, start) < min(right, end) or (left == right and start <= left < end))
        show_offsets = zone is None or left_z.utcoffset() != right_z.utcoffset()
        first = format_time_label(left_z, offset=show_offsets)
        last = format_time_label(right_z, date=left_z.date() != right_z.date(), offset=show_offsets)
        intervals.append({
            "start_iso": analytics.stamp(left_z),
            "end_iso": analytics.stamp(right_z),
            "text": f"{first} {'截至' if is_open else '至'} {last}",
            "is_open": is_open,
        })
    closed_us = totals.get(False, 0)
    prov_us = totals.get(True, 0)
    rounded = analytics.durations(closed_us, prov_us)
    parts = []
    if False in totals:
        parts.append("已记录 " + minutes_text(closed_us, rounded["closed_minutes"]))
    if True in totals:
        parts.append("暂计 " + minutes_text(prov_us, rounded["provisional_minutes"]))
    return {
        "kind": "session",
        "module_id": record["module_id"],
        "module_label": labels[record["module_id"]],
        "title": record["title"],
        "workflow_status": record["workflow_status"],
        "state_label": SESSION_LABELS[record["workflow_status"]],
        "evidence_status": record["evidence_status"],
        "evidence_label": EVIDENCE_LABELS[record["evidence_status"]],
        "duration_text": " · ".join(parts),
        "closed_microseconds": closed_us,
        "provisional_microseconds": prov_us,
        "intervals": intervals,
        "date": left_z.date().isoformat(),
        "dates": sorted(dates),
        "sort_at": left.isoformat(timespec="microseconds"),
    }


def serialize_activity_record(record, labels, zone):
    instant = analytics.utc(record["occurred_at"])
    occurred = instant.astimezone(zone)
    note = record["fields"].get("note")
    completion = record.get("completion_status")
    return {
        "kind": "activity",
        "module_id": record["module_id"],
        "module_label": labels[record["module_id"]],
        "title": record["title"],
        "note": note if isinstance(note, str) else "",
        "completion_status": completion,
        "state_label": COMPLETION_LABELS.get(completion, ""),
        "evidence_status": record["evidence_status"],
        "evidence_label": EVIDENCE_LABELS[record["evidence_status"]],
        "occurred_iso": analytics.stamp(occurred),
        "occurred_label": format_time_label(occurred, offset=zone is None),
        "date": occurred.date().isoformat(),
        "sort_at": instant.isoformat(timespec="microseconds"),
    }


def serialize_metrics(values):
    groups = values.get("metrics", {}).get("groups", [])
    items = []
    for g in groups:
        agg = g.get("aggregate") or {}
        if agg.get("status") != "data" or agg.get("value") is None:
            continue
        items.append({
            "name": g.get("name", ""),
            "value": agg["value"],
            "value_text": agg["value"] if isinstance(agg["value"], str) else json.dumps(agg["value"]),
            "unit": g.get("unit") or "",
            "aggregation": g.get("aggregation", ""),
            "module_id": g.get("module_id"),
            "metric_id": g["metric_id"],
            "definition_revision": g["definition_revision"],
        })
    return items


def serialize_scope(values, window):
    sessions, activities = values["sessions"], values["activities"]
    daily = []
    for day, bounds in zip(sessions["daily"], window["dates"], strict=True):
        us = day["closed_microseconds"]
        has_data = day["closed_status"] == "data"
        rounded = day["closed_minutes"]
        daily.append({
            "date": day["date"],
            "label": day["date"][5:].replace("-", "/"),
            "closed_microseconds": us,
            "has_data": has_data,
            "minutes_short": minutes_text(us, rounded, chart=True) if has_data else "—",
            "minutes_full": minutes_text(us, rounded) if has_data else "无已记录时段",
            "incomplete": bounds["incomplete"],
        })
    return {
        "closed_status": sessions["closed_status"],
        "closed_microseconds": sessions["closed_microseconds"],
        "closed_text": duration(sessions, "closed"),
        "provisional_status": sessions["provisional_status"],
        "provisional_microseconds": sessions["provisional_microseconds"],
        "provisional_text": provisional_note(sessions),
        "session_count": sessions["record_count"],
        "activity_count": activities["record_count"],
        "unknown_time": activities["coverage"]["exclusions"]["unknown_time"],
        "evidence": {
            "sessions": sessions["coverage"]["included_evidence_counts"],
            "activities": activities["coverage"]["included_evidence_counts"],
        },
        "completion_counts": activities["completion_counts"],
        "workflow_counts": sessions["workflow_counts"],
        "daily": daily,
        "metrics": serialize_metrics(values),
    }


def render(reports, generated_at, *, schedules=None):
    modules = reports[0]["modules"]
    window0 = reports[0]["window"]
    zone = ZoneInfo(window0["timezone"]) if window0["timezone_source"] == "iana" else None
    duplicates = Counter(module["name"] for module in modules)
    labels = {
        m["id"]: m["name"] + (f" · {m['id']}" if duplicates[m["name"]] > 1 else "") + STATES[m["effective_state"]]
        for m in modules
    }
    module_meta = build_module_tree(modules, labels)
    by_mod_id = {m["id"]: m for m in modules}
    widest_activities = reports[-1]["totals"]["activities"]["records"]
    for entry in module_meta:
        sub = set(entry["subtree_ids"])
        since_dates = [analytics.utc(by_mod_id[mid]["created_at"]).astimezone(zone).date().isoformat() for mid in sub]
        for rec in widest_activities:
            if rec["module_id"] in sub and rec.get("occurred_at"):
                since_dates.append(analytics.utc(rec["occurred_at"]).astimezone(zone).date().isoformat())
        entry["since"] = min(since_dates)
        if schedules and entry["id"] in schedules and schedules[entry["id"]] is not None:
            entry["schedule"] = schedules[entry["id"]]

    periods_payload = {}
    for report in reports:
        window = report["window"]
        by_module = {"all": serialize_scope(report["totals"], window)}
        for m in report["modules"]:
            by_module[m["id"]] = serialize_scope(m, window)
        days = [(d["date"], analytics.utc(d["start_at"]), analytics.utc(d["end_at"])) for d in window["dates"]]
        sessions_list = [serialize_session_record(r, labels, zone, days) for r in report["totals"]["sessions"]["records"]]
        activities_list = [serialize_activity_record(r, labels, zone) for r in report["totals"]["activities"]["records"]]
        periods_payload[str(window["days"])] = {
            "window": serialize_window(window, zone),
            "scopes": by_module,
            "subtree_scopes": {mid: serialize_scope(values, window) for mid, values in report["subtree_totals"].items()},
            "records": {"sessions": sessions_list, "activities": activities_list},
        }

    generated_label = datetime.fromisoformat(generated_at).astimezone(zone).strftime("%Y/%m/%d %H:%M")
    zone_label = window0["timezone"] if zone else "本机时区"
    payload = {
        "generated_at": generated_at,
        "generated_label": generated_label,
        "generated_day": datetime.fromisoformat(generated_at).astimezone(zone).date().isoformat(),
        "zone_label": zone_label,
        "modules": module_meta,
        "periods": periods_payload,
    }
    # Keep user text out of the HTML parser's script markup states.
    safe_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")

    options = "".join(
        f'<option value="{escape(m["id"])}">{"\u00a0\u00a0" * m["depth"]}{"└ " if m["depth"] else ""}{escape(m["label"])}</option>'
        for m in module_meta
    )
    shell = DashboardTemplate(files(__package__).joinpath("_dashboard.html").read_text(encoding="utf-8"))
    return shell.substitute(
        report_state="rendered",
        options=options,
        data_json=safe_json,
    )


def write_report(path, destination, *, timezone_name, as_of, schedules=None):
    destination = Path(destination).expanduser().absolute()
    if destination.suffix.lower() != ".html":
        raise ContractError("VALIDATION_ERROR", "Report destination must end in .html")
    if not destination.parent.is_dir():
        raise ContractError("NOT_FOUND", "Report destination parent directory does not exist")
    if destination.exists() or destination.is_symlink():
        raise ContractError("CONFLICT", "Report destination exists; choose a new .html file")

    generated_at = service.now()
    reports = list(analytics._report_windows(
        path, PERIODS, timezone_name,
        generated_at if as_of is None else as_of,
        include_details=True,
    ))
    content = render(reports, generated_at, schedules=schedules)
    try:
        stream = destination.open("x", encoding="utf-8", newline="\n")
    except FileExistsError as exc:
        raise ContractError("CONFLICT", "Report destination exists; choose a new .html file") from exc
    try:
        with stream:
            stream.write(content)
    except (OSError, UnicodeError):
        try:
            destination.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return {
        "schema_version": 1,
        "status": "ok",
        "result": {
            "destination": str(destination),
            "as_of": reports[0]["window"]["end_at"],
            "generated_at": generated_at,
        },
    }
