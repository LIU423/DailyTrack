"""M7 current-record analytics. No mutation, cache, adapter or network boundary."""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import TypeAdapter, ValidationError

from . import service
from .contracts import ContractError, OffsetTime
from .domain import effective_state
from .storage import check_version, connect

EVIDENCE = ("unknown", "unverified", "confirmed", "verified")
COMPLETION = ("unknown", "complete", "incomplete")
ACTIVITY_COMPLETION = ("unknown", "complete", "partial", "incomplete")
WORKFLOW = ("todo", "in_progress", "done", "cancelled")
SPECS = {"activities": ("activity_revisions", "event_id"),
         "metrics": ("metric_revisions", "observation_id"),
         "sessions": ("session_revisions", "session_id"),
         "tasks": ("task_revisions", "task_id")}


def invalid(message):
    raise ContractError("VALIDATION_ERROR", message)


def utc(value):
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def stamp(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class Calendar:
    """None denotes OS local conversions, resolved separately at every instant."""

    zone: ZoneInfo | None

    def local(self, instant):
        return instant.astimezone(self.zone) if self.zone else instant.astimezone()

    def midnight(self, day):
        return datetime.combine(day, time.min, tzinfo=self.zone).astimezone(timezone.utc)


def make_window(days, timezone_name, as_of):
    if type(days) is not int or days not in (7, 30):
        invalid("days must be 7 or 30")
    if not isinstance(timezone_name, str):
        invalid("timezone must be an IANA name; use --timezone Asia/Shanghai")
    try:
        end = TypeAdapter(OffsetTime).validate_python(service.now() if as_of is None else as_of, strict=True)
        if end.utcoffset().total_seconds() % 60:
            invalid("as_of offset must use whole minutes, e.g. +08:00")
        end = end.astimezone(timezone.utc)
    except (ValidationError, ValueError, TypeError, OverflowError):
        invalid("as_of requires an ISO calendar timestamp with explicit offset, e.g. 2026-11-17T12:00:00+08:00")
    warnings = []
    try:
        calendar = Calendar(ZoneInfo(timezone_name))
    except (ZoneInfoNotFoundError, ValueError):
        calendar = Calendar(None)
        warnings.append({"code": "TIMEZONE_FALLBACK", "message":
                         "IANA 时区无效或数据缺失；使用机器时区。请确认机器时区和夏令时设置，"
                         "用 --timezone / LIFE_OS_TIMEZONE 指定有效 IANA 时区；缺少数据时安装 tzdata。"})
    try:
        local = calendar.local(end)
        today = local.date()
        first = today - timedelta(days=days - 1)
        buckets = []
        for index in range(days):
            day = first + timedelta(days=index)
            start = calendar.midnight(day)
            stop = min(calendar.midnight(day + timedelta(days=1)), end)
            buckets.append({"date": day.isoformat(), "start_at": stamp(start),
                            "end_at": stamp(max(start, stop)), "incomplete": day == today})
        start = calendar.midnight(first)
    except (ValueError, OverflowError, OSError):
        invalid("as_of/window cannot be represented in this timezone; check date and machine timezone settings")
    info = {"days": days, "timezone_requested": timezone_name,
            "timezone": timezone_name if calendar.zone else f"machine ({local.tzname()}, {local.utcoffset()})",
            "timezone_source": "iana" if calendar.zone else "machine", "as_of_local": local.isoformat(),
            "start_at": stamp(start), "end_at": stamp(end), "today_incomplete": True, "dates": buckets}
    return info, calendar, start, end, warnings


def counts(records, key, values):
    tally = Counter(r.get(key) for r in records)
    return {value: tally[value] for value in values}


def coverage(records, revision_rows):
    return {"revision_rows": revision_rows, "superseded_revisions": revision_rows - len(records),
            "latest_records": len(records), "evidence_counts": counts(records, "evidence_status", EVIDENCE),
            "included_records": 0, "included_evidence_counts": dict.fromkeys(EVIDENCE, 0),
            "exclusions": dict.fromkeys(("evidence", "unknown_time", "no_due_at", "outside_window"), 0)}


def select(records, revision_rows, evidence, start, end, *, time_key=None, intersects=None):
    info, included = coverage(records, revision_rows), []
    for record in records:
        reason = None
        if record["evidence_status"] not in evidence:
            reason = "evidence"
        elif time_key and record[time_key] is None:
            reason = "no_due_at" if time_key == "due_at" else "unknown_time"
        elif time_key and not start <= utc(record[time_key]) < end:
            reason = "outside_window"
        elif intersects is not None and not intersects(record):
            reason = "outside_window"
        if reason:
            info["exclusions"][reason] += 1
        else:
            included.append(record)
    info["included_records"] = len(included)
    info["included_evidence_counts"] = counts(included, "evidence_status", EVIDENCE)
    return info, included


def completion(records, values=COMPLETION):
    result = counts(records, "completion_status", values)
    result["not_applicable"] = sum(r.get("completion_status") is None for r in records)
    return result


def activities(records, revision_rows, evidence, start, end, calendar, window, *, event_names=None):
    info, included = select(records, revision_rows, evidence, start, end, time_key="occurred_at")
    daily = Counter(calendar.local(utc(r["occurred_at"])).date().isoformat() for r in included)
    groups = Counter((r["module_id"], r["event_type_id"], r["definition_revision"]) for r in included)
    result = {"coverage": info, "record_count": len(included), "zero_coverage_status": "unknown",
            "completion_counts": completion(included, ACTIVITY_COMPLETION),
            "by_definition": [{"module_id": key[0], "event_type_id": key[1], "definition_revision": key[2],
                               "record_count": value} for key, value in sorted(groups.items())],
            "daily": [{"date": day["date"], "record_count": daily[day["date"]],
                       "zero_coverage_status": "unknown"} for day in window["dates"]]}
    if event_names is not None:
        result["records"] = [
            {"title": event_names[(r["module_id"], r["definition_revision"], r["event_type_id"])],
             "module_id": r["module_id"], "occurred_at": r["occurred_at"],
             "evidence_status": r["evidence_status"], "completion_status": r["completion_status"],
             "fields": r["fields"]}
            for r in sorted(included, key=lambda r: utc(r["occurred_at"]), reverse=True)
        ]
    return result


def json_number(value):
    if value == value.to_integral_value():
        return int(value)
    converted = float(value)
    if not converted < float("inf") or not converted > -float("inf") or (converted == 0 and value != 0):
        invalid("Metric aggregate exceeds the finite JSON numeric range")
    return converted


def aggregate(records, operation):
    if not records:
        return {"status": "no_data", "value": None}
    if operation == "none":
        return {"status": "not_aggregated", "value": None}
    if operation == "count":
        return {"status": "data", "value": len(records)}
    if operation == "last":
        last = max(records, key=lambda r: (utc(r["occurred_at"]), utc(r["recorded_at"]), r["observation_id"]))
        return {"status": "data", "value": last["value"], "observation_id": last["observation_id"]}
    values = [Decimal(str(r["value"])) for r in records]
    with localcontext() as context:
        # Preserve tiny terms through cancellation of large terms. Precision
        # spans all exponents, rather than only the widest individual value.
        context.prec = max(v.adjusted() for v in values) - min(v.as_tuple().exponent for v in values) + len(str(len(values))) + 33
        if operation == "sum":
            value = sum(values)
        elif operation == "mean":
            value = sum(values) / len(values)
        else:
            value = min(values) if operation == "min" else max(values)
        number = json_number(value)
    return {"status": "data", "value": number}


def metrics(records, revision_rows, evidence, start, end, definitions, row_counts):
    info, included = select(records, revision_rows, evidence, start, end, time_key="occurred_at")
    grouped = defaultdict(list)
    for record in records:
        grouped[(record["module_id"], record["metric_id"], record["definition_revision"])].append(record)
    groups = []
    for key, observations in sorted(grouped.items()):
        definition = definitions[(key[0], key[2])]
        definition = next(d for d in definition["metrics"] if d["id"] == key[1])
        nrows = sum(row_counts[r["observation_id"]] for r in observations)
        group_coverage, selected = select(observations, nrows, evidence, start, end, time_key="occurred_at")
        zeroes = [r for r in selected if type(r["value"]) in (int, float) and r["value"] == 0]
        groups.append({"module_id": key[0], "metric_id": key[1], "definition_revision": key[2],
                       "name": definition["name"], "value_type": definition["value_type"], "unit": definition["unit"],
                       "aggregation": definition["aggregation"], "coverage": group_coverage,
                       "aggregate": aggregate(selected, definition["aggregation"]),
                       "confirmed_zero_observations": sum(r["confirmation"] is not None for r in zeroes),
                       "verified_zero_observations": sum(r["evidence_status"] == "verified" for r in zeroes),
                       "zero_coverage_status": "unknown"})
    return {"coverage": info, "record_count": len(included), "status": "data" if included else "no_data",
            "zero_coverage_status": "unknown", "groups": groups}


def microseconds(delta):
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def durations(closed, provisional):
    def minutes(value):
        with localcontext() as context:
            context.prec = 40
            return str((Decimal(value) / 60_000_000).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return {"closed_microseconds": closed, "provisional_microseconds": provisional,
            "closed_minutes": minutes(closed), "provisional_minutes": minutes(provisional)}


def clipped(record, start, end):
    for interval in record["intervals"]:
        left = utc(interval["start"]["at"])
        right = utc(interval["end"]["at"]) if interval["end"] else end
        # A recorded zero-length closed interval is a fact, not missing data.
        if left == right and interval["end"] is not None and start <= left < end:
            yield left, right, False
        elif max(left, start) < min(right, end):
            yield max(left, start), min(right, end), interval["end"] is None


def sessions(records, revision_rows, evidence, start, end, window, *, include_details=False):
    info, included = select(records, revision_rows, evidence, start, end,
                            intersects=lambda r: next(clipped(r, start, end), None) is not None)
    daily = {day["date"]: [0, 0, 0, 0] for day in window["dates"]}
    closed, provisional = 0, 0
    interval_counts = [0, 0]
    details = []
    for record in included:
        intervals = list(clipped(record, start, end)) if include_details else clipped(record, start, end)
        for left, right, is_open in intervals:
            interval_counts[int(is_open)] += 1
            value = microseconds(right - left)
            if is_open:
                provisional += value
            else:
                closed += value
            for day in window["dates"]:
                a, b = max(left, utc(day["start_at"])), min(right, utc(day["end_at"]))
                if a < b or (left == right and utc(day["start_at"]) <= left < utc(day["end_at"])):
                    daily[day["date"]][int(is_open)] += microseconds(b - a)
                    daily[day["date"]][2 + int(is_open)] += 1
        if include_details:
            details.append({"title": record["title"], "module_id": record["module_id"],
                            "evidence_status": record["evidence_status"], "workflow_status": record["workflow_status"],
                            "intervals": intervals})
    def availability(closed_count, open_count):
        return {"closed_intervals": closed_count, "open_intervals": open_count,
                "closed_status": "data" if closed_count else "no_data",
                "provisional_status": "data" if open_count else "no_data"}
    result = {"coverage": info, "record_count": len(included), **durations(closed, provisional),
            **availability(*interval_counts),
            "status": "data" if included else "no_data", "zero_coverage_status": "unknown",
            "workflow_counts": counts(included, "workflow_status", ("running", "paused", "ended", "cancelled")),
            "duration_semantics": "recorded_effort_not_deduplicated",
            "daily": [{"date": date, **durations(*values[:2]), **availability(*values[2:]), "zero_coverage_status": "unknown"}
                      for date, values in daily.items()]}
    if include_details:
        result["records"] = sorted(details, key=lambda r: r["intervals"][-1][0], reverse=True)
    return result


def tasks(records, revision_rows, evidence, start, end):
    info, included = select(records, revision_rows, evidence, start, end, time_key="due_at")
    denominator = [r for r in included if r["workflow_status"] != "cancelled"]
    numerator = sum(r["workflow_status"] == "done" and r["completion_status"] == "complete" for r in denominator)
    return {"coverage": info, "due_tasks": len(included), "numerator": numerator, "denominator": len(denominator),
            "completion_rate": numerator / len(denominator) if denominator else None,
            "rate_status": "data" if denominator else "not_applicable", "zero_coverage_status": "unknown",
            "workflow_counts": counts(included, "workflow_status", WORKFLOW), "completion_counts": completion(included),
            "noncancelled_completion_counts": completion(denominator)}


def report(path, *, days=7, timezone_name="Asia/Shanghai", as_of=None, module_id=None, subtree=False, evidence=None):
    """One consistent, read-only SQLite snapshot; current facts, not history as of end."""
    result, = _report_windows(path, (days,), timezone_name, as_of, module_id, subtree, evidence)
    return {"schema_version": 1, "status": "ok", "result": result}


def latest_records(conn, kind, *, module_ids=None):
    table, id_key = SPECS[kind]
    # The table and column names come from SPECS. Exact module IDs are data.
    query = f"SELECT record FROM {table}"
    parameters = ()
    if module_ids is not None:
        query += " WHERE module_id IN (SELECT value FROM json_each(?))"
        parameters = (json.dumps(sorted(module_ids)),)
    latest, tally = {}, Counter()
    for row in conn.execute(query + f" ORDER BY {id_key}, revision", parameters):
        record = json.loads(row["record"])
        # Revisions retain the original module. Apply the scope before selection.
        latest[record[id_key]] = record
        tally[record[id_key]] += 1
    return list(latest.values()), tally


def _report_windows(path, periods, timezone_name, as_of, module_id=None, subtree=False, evidence=None, *,
                    include_details=False):
    """Calculate M7 results for one or more periods from the same current facts."""
    if type(subtree) is not bool or (subtree and module_id is None):
        invalid("subtree requires module_id and must be boolean")
    if module_id is not None:
        try:
            module_id = str(UUID(str(module_id)))
        except (ValueError, TypeError, AttributeError):
            invalid("module_id must be a UUID")
    if evidence is None:
        evidence = list(EVIDENCE)
    if not isinstance(evidence, (list, tuple)) or not evidence or any(type(e) is not str or e not in EVIDENCE for e in evidence):
        invalid("evidence must be a nonempty list of unknown/unverified/confirmed/verified")
    evidence = [e for e in EVIDENCE if e in evidence]
    windows = []
    for days in periods:
        parameters = make_window(days, timezone_name, as_of)
        windows.append(parameters)
        as_of = parameters[3]

    def collect_subtree(root_id):
        result = {root_id}
        pending = [root_id]
        while pending:
            for child in children[pending.pop()]:
                if child not in result:
                    result.add(child)
                    pending.append(child)
        return result

    conn = connect(path, readonly=True)
    try:
        conn.execute("BEGIN")
        check_version(conn)
        modules = service.read_modules(conn)
        if module_id is not None and module_id not in modules:
            raise ContractError("NOT_FOUND", "Module does not exist")
        selected = set(modules) if module_id is None else {module_id}
        children = defaultdict(list)
        if subtree or include_details:
            for module in modules.values():
                children[module["parent_id"]].append(module["id"])
        if subtree:
            selected = collect_subtree(module_id)
        facts, row_counts, outside = {}, {}, {}
        for kind in SPECS:
            latest, row_counts[kind] = latest_records(conn, kind)
            facts[kind] = [r for r in latest if r["module_id"] in selected]
            outside[kind] = len(latest) - len(facts[kind])
        definitions = {(r["module_id"], r["revision"]): json.loads(r["config"])
                       for r in conn.execute("SELECT module_id, revision, config FROM module_config_revisions")}
    finally:
        conn.close()

    event_names = None
    subtree_ids = {}
    if include_details:
        event_names = {(mid, revision, item["id"]): item["name"]
                       for (mid, revision), config in definitions.items() for item in config["event_types"]}
        subtree_ids = {mid: collect_subtree(mid) & selected for mid in sorted(selected) if children.get(mid)}

    def summarize(ids, window, calendar, start, end, *, details=False):
        output = {}
        for kind, (_, id_key) in SPECS.items():
            records = [r for r in facts[kind] if r["module_id"] in ids]
            nrows = sum(row_counts[kind][r[id_key]] for r in records)
            args = records, nrows, evidence, start, end
            if kind == "activities":
                output[kind] = activities(*args, calendar, window, event_names=event_names if details else None)
            elif kind == "metrics":
                output[kind] = metrics(*args, definitions, row_counts[kind])
            elif kind == "sessions":
                output[kind] = sessions(*args, window, include_details=details)
            else:
                output[kind] = tasks(*args)
        return output

    for window, calendar, start, end, warnings in windows:
        result = {"window": window,
               "scope": {"module_id": module_id, "subtree": subtree, "hierarchy": "current",
                         "include_inactive": True, "module_ids": sorted(selected)},
               "selection": {"revision_policy": "current_latest", "recorded_at_cutoff": False,
                             "historical_snapshot": False, "evidence": evidence},
               "warnings": warnings, "outside_scope": outside,
               "totals": summarize(selected, window, calendar, start, end, details=include_details),
               "modules": [{**modules[mid], "effective_state": effective_state(modules, mid),
                            **summarize({mid}, window, calendar, start, end)}
                           for mid in sorted(selected)]}
        if include_details:
            result["subtree_totals"] = {
                mid: result["totals"] if ids == selected else summarize(ids, window, calendar, start, end)
                for mid, ids in subtree_ids.items() if len(ids) > 1
            }
        yield result


def human_summary(result):
    window, totals = result["window"], result["totals"]
    lines = [f"最近 {window['days']} 日 · {window['timezone']} · 今天尚未结束",
             f"[{window['start_at']}, {window['end_at']})",
             "采用当前模块树和最新修订（含禁用/归档历史）；后来补录/更正可改变结果。",
             "零值仅表示所选记录的结果；整窗零值确认范围未知。"]
    lines.extend(w["message"] for w in result["warnings"])

    def section(title, values):
        a, s, t = values["activities"], values["sessions"], values["tasks"]
        rate = f"{t['completion_rate']:.2%}" if t["completion_rate"] is not None else "N/A"
        closed = s['closed_minutes'] + " 分钟" if s["closed_status"] == "data" else "无数据"
        provisional = s['provisional_minutes'] + " 分钟" if s["provisional_status"] == "data" else "无数据"
        lines.extend([title, f"  活动 {a['record_count']} 条；未知发生时间 {a['coverage']['exclusions']['unknown_time']} 条",
                      f"  记录投入 {closed}；running 临时投入 {provisional}（重叠不去重）",
                      f"  到期完成 {t['numerator']}/{t['denominator']} · {rate}；反馈未知 {t['completion_counts']['unknown']}，"
                      f"未完成 {t['completion_counts']['incomplete']}，取消 {t['workflow_counts']['cancelled']}"])
        for group in values["metrics"]["groups"]:
            value = group["aggregate"]["value"]
            display = json.dumps(value, ensure_ascii=False) if value is not None else "无数据/未聚合"
            lines.append(f"  指标 {group['name']} [{group['module_id']}/{group['metric_id']} r{group['definition_revision']}, "
                         f"{group['unit']}, {group['aggregation']}]：{display} ({group['aggregate']['status']})；"
                         f"确认零观察 {group['confirmed_zero_observations']}，核验零观察 {group['verified_zero_observations']}")
        if not values["metrics"]["groups"]:
            lines.append("  指标：无数据")
        for kind, value in values.items():
            c = value["coverage"]
            lines.append(f"  {kind}：最新 {c['latest_records']}，纳入 {c['included_records']}，"
                         f"证据 {json.dumps(c['evidence_counts'], ensure_ascii=False)}；排除 {json.dumps(c['exclusions'], ensure_ascii=False)}")

    section("合计", totals)
    for module in result["modules"]:
        section(f"模块 {module['name']} · {module['id']} · {module['effective_state']}", {k: module[k] for k in SPECS})
    return "\n".join(lines)
