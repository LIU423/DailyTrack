"""Render an M8-inspired editorial Notion dashboard and sanitized ChatGPT/MCP prompt."""

from collections import defaultdict
from contextlib import closing
from decimal import Decimal
import math
from zoneinfo import ZoneInfo

from . import notion_api as api, planning, service, storage
from .contracts import ContractError
from .projection import MODULES, SUMMARY, active_routes, canonical, timestamp

DASHBOARD_ICON = "🌿"
MODULE_ICONS = {"active": "🌿", "disabled": "⏸️", "archived": "📦"}
SUMMARY_ICONS = {"summary:7d": "📊", "summary:30d": "🗓️"}
STATE_SUFFIX = {"active": "", "disabled": " · 已停用", "archived": " · 已归档"}
MAX_MODULE_LINES = 36

PINE = "#1F4D3B"
CHARCOAL = "#25332A"
STONE = "#8A8279"


def text(content, *, bold=False, code=False, color="default"):
    item = {"type": "text", "text": {"content": content}}
    annotations = {}
    if bold:
        annotations["bold"] = True
    if code:
        annotations["code"] = True
    if color != "default":
        annotations["color"] = color
    if annotations:
        item["annotations"] = annotations
    return item


def equation(expression):
    return {"type": "equation", "equation": {"expression": expression}}


def kpi_number(value, *, color=PINE):
    return equation(f"\\color{{{color}}}{{\\LARGE{{\\mathbf{{{value}}}}}}}")


def section_label(en_tag, zh_title):
    return paragraph_block([
        equation(f"\\color{{{STONE}}}{{\\scriptsize{{\\mathbf{{{en_tag}}}}}}}"),
        text(f"   {zh_title}", color="gray"),
    ])


def callout_block(rich_text, *, emoji, color="gray_background"):
    return {
        "object": "block",
        "type": "callout",
        "callout": {"rich_text": rich_text, "icon": api.emoji_icon(emoji), "color": color},
    }


def paragraph_block(rich_text):
    return {"object": "block", "type": "paragraph", "paragraph": {"rich_text": rich_text}}


def column_block(children, *, width_ratio):
    return {"object": "block", "type": "column", "column": {"width_ratio": width_ratio, "children": children}}


def column_list_block(columns):
    return {"object": "block", "type": "column_list", "column_list": {"children": columns}}


def divider_block():
    return {"object": "block", "type": "divider", "divider": {}}


def toggle_block(title, children):
    return {"object": "block", "type": "toggle", "toggle": {"rich_text": [text(title, color="gray")], "children": children}}


def table_block(headers, rows):
    table_rows = [
        {"object": "block", "type": "table_row", "table_row": {"cells": [[text(cell, bold=True)] for cell in headers]}}
    ]
    for row in rows:
        table_rows.append({
            "object": "block",
            "type": "table_row",
            "table_row": {"cells": [[text(cell)] for cell in row]},
        })
    return {
        "object": "block",
        "type": "table",
        "table": {
            "table_width": len(headers),
            "has_column_header": True,
            "has_row_header": False,
            "children": table_rows,
        },
    }


def format_decimal(value):
    normalized = f"{Decimal(str(value)):.2f}"
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    return normalized


def format_duration(status, minutes_value, *, microseconds=None):
    if status != "data" or minutes_value is None:
        return "—"
    if microseconds is not None and 0 < microseconds < 60_000_000:
        return "不足 1 分钟"
    amount = Decimal(str(minutes_value))
    if amount == 0:
        return "0 分钟"
    if amount < 1:
        return "不足 1 分钟"
    if amount >= 60:
        hours = int(amount // 60)
        rem = amount - hours * 60
        if rem == 0:
            return f"{hours} 小时"
        return f"{hours} 小时 {format_decimal(rem)} 分钟"
    return f"{format_decimal(amount)} 分钟"


def duration_kpi_tokens(status, minutes_value, *, color=PINE):
    if status != "data" or minutes_value is None:
        return [kpi_number("-", color=STONE)]
    amount = Decimal(str(minutes_value))
    if amount == 0:
        return [kpi_number("0", color=CHARCOAL), text(" 分钟", color="gray")]
    if amount < 1:
        return [kpi_number("<1", color=color), text(" 分钟", color="gray")]
    if amount >= 60:
        hours = int(amount // 60)
        rem = amount - hours * 60
        if rem == 0:
            return [kpi_number(str(hours), color=color), text(" 小时", color="gray")]
        return [
            kpi_number(str(hours), color=color), text(" 小时 ", color="gray"),
            kpi_number(format_decimal(rem), color=color), text(" 分钟", color="gray"),
        ]
    return [kpi_number(format_decimal(amount), color=color), text(" 分钟", color="gray")]


def completion_bar(complete, incomplete, partial=0, width=10):
    decided = complete + partial + incomplete
    if decided <= 0:
        return None
    ratio = (complete + partial * 0.5) / decided
    filled = round(ratio * width)
    pct = round(ratio * 100)
    part = f" · 部分 {partial}" if partial else ""
    return f"{'▰' * filled}{'▱' * (width - filled)}  {pct}%（完成 {complete}{part} / 明确反馈 {decided}）"


def short_date(iso_date, *, incomplete=False):
    label = iso_date[5:].replace("-", "/")
    return f"{label}·今" if incomplete else label


def window_span(summary, zone):
    start = timestamp(summary["window_start"]).astimezone(zone).date()
    end = timestamp(summary["as_of"]).astimezone(zone).date()
    return f"{start:%m/%d}–{end:%m/%d}"


def day_rhythm_symbol(day):
    parts = []
    if day["complete"]:
        parts.append("🟩")
    if day.get("partial"):
        parts.append("◧")
    if day["incomplete_count"]:
        parts.append("▫")
    if day["not_applicable"] and not parts:
        parts.append("⬜")
    if not parts:
        parts.append("○")
    return " ".join(parts)


def day_rhythm_summary(day):
    parts = []
    if day["complete"]:
        parts.append(f"🟩 {day['complete']} 完成")
    if day.get("partial"):
        parts.append(f"◧ {day['partial']} 部分")
    if day["incomplete_count"]:
        parts.append(f"▫ {day['incomplete_count']} 未做")
    if day["unknown"]:
        parts.append(f"○ {day['unknown']} 未知")
    if day["not_applicable"]:
        parts.append(f"⬜ {day['not_applicable']} 偶发")
    return " · ".join(parts) if parts else "○ 无记录（未知）"


def order_modules(rows):
    by_sid = {row["source_id"]: row for row in rows}
    children = defaultdict(list)
    roots = []
    for row in rows:
        parent = row["parent_source_id"]
        if parent and parent in by_sid and parent != row["source_id"]:
            children[parent].append(row)
        else:
            roots.append(row)
    key = lambda row: (row["title"], row["source_id"])
    roots.sort(key=key)
    for items in children.values():
        items.sort(key=key)
    ordered = []
    visited = set()

    def walk(node, depth):
        sid = node["source_id"]
        if sid in visited:
            return
        visited.add(sid)
        ordered.append((node, depth))
        for child in children.get(sid, ()):
            walk(child, depth + 1)

    for root in roots:
        walk(root, 0)
    return ordered


def mermaid_duration_chart(daily_7d):
    labels = ", ".join(f'"{short_date(day["date"], incomplete=day["incomplete"])}"' for day in daily_7d)
    values = [day["closed_minutes"] if day["closed_status"] == "data" and day["closed_minutes"] is not None else 0
              for day in daily_7d]
    peak = max(values, default=0)
    if peak <= 5:
        upper = max(1, math.ceil(peak))
    else:
        upper = max(10, int(math.ceil(peak * 1.15 / 5.0) * 5))
    bars = ", ".join(format_decimal(v) for v in values)
    chart = "\n".join([
        "xychart-beta",
        '    title "近 7 日已记录时长（分钟）"',
        f"    x-axis [{labels}]",
        f'    y-axis "分钟" 0 --> {upper}',
        f"    bar [{bars}]",
    ])
    return {
        "object": "block",
        "type": "code",
        "code": {"rich_text": [text(chart)], "language": "mermaid"},
    }


def mermaid_status_pie(summary, title):
    slices = [
        ("完成", summary["completion_complete_count"]),
        ("部分", summary.get("completion_partial_count", 0)),
        ("未做", summary["completion_incomplete_count"]),
        ("偶发动态", summary["completion_not_applicable_count"]),
        ("未知", summary["completion_unknown_count"]),
    ]
    lines = ["pie showData", f"    title {title}"]
    for label, count in slices:
        if count > 0:
            lines.append(f'    "{label}" : {count}')
    return {
        "object": "block",
        "type": "code",
        "code": {"rich_text": [text("\n".join(lines))], "language": "mermaid"},
    }


def kpi_card(title, number_tokens, subtitle, *, emoji, color="gray_background"):
    return column_block([callout_block([
        text(f"{title}\n", color="gray"),
        *number_tokens,
        text(f"\n{subtitle}", color="gray"),
    ], emoji=emoji, color=color)], width_ratio=0.25)


def render_dashboard_blocks(projection, *, timezone_name=None, now_iso=None):
    """Build top-level Notion blocks (max 2 levels deep) for one atomic append."""
    preview = projection.preview()
    modules = preview[MODULES]
    summaries = {row["source_id"]: row for row in preview[SUMMARY]}
    s7 = summaries.get("summary:7d")
    s30 = summaries.get("summary:30d")
    daily_7d = projection.daily_preview()

    tz_name = s7["timezone"] if s7 else (timezone_name or "UTC")
    zone = ZoneInfo(tz_name)
    as_of_local = timestamp(projection.as_of).astimezone(zone)
    generated_local = timestamp(projection.generated_at).astimezone(zone)
    current = timestamp(service.now() if now_iso is None else now_iso).astimezone(zone)
    stale = bool(s7 and as_of_local.date() < current.date())

    blocks = []
    if s7 and s30:
        span_line = f"近 7 日 {window_span(s7, zone)}   ·   近 30 日 {window_span(s30, zone)}   ·   本地 SQLite 只读投影"
        if stale:
            banner = callout_block([
                text("旧摘要", bold=True, color="orange"),
                text(f"   截至 {as_of_local:%Y/%m/%d %H:%M} ({tz_name}) · 跨日未刷新，等待本机同步\n", color="gray"),
                text(span_line, color="gray"),
            ], emoji="🕰️", color="yellow_background")
        else:
            banner = callout_block([
                text("● 已同步", bold=True, color="green"),
                text(f"   截至 {as_of_local:%Y/%m/%d %H:%M} ({tz_name})\n", color="gray"),
                text(span_line, color="gray"),
            ], emoji="🌿", color="brown_background")
    else:
        banner = callout_block([
            text("统计已暂停", bold=True),
            text(f"   更新于 {generated_local:%Y/%m/%d %H:%M} ({tz_name})\n", color="gray"),
            text("当前未启用统计汇总范围，仅同步获批模块目录。", color="gray"),
        ], emoji="⏸️", color="gray_background")
    blocks.append(banner)

    has_timing_7d = bool(s7 and s7["closed_duration_status"] == "data" and (s7["closed_minutes"] or 0) > 0)
    has_timing_30d = bool(s30 and s30["closed_duration_status"] == "data" and (s30["closed_minutes"] or 0) > 0)
    has_7d_activity = bool(s7 and s7["activity_count"] > 0)
    has_30d_activity = bool(s30 and s30["activity_count"] > 0)

    mode = "paused"
    if s7 and s30:
        blocks.append(section_label("OVERVIEW", "核心概览"))
        dur7_text = format_duration(s7["closed_duration_status"], s7["closed_minutes"])
        dur30_text = format_duration(s30["closed_duration_status"], s30["closed_minutes"])

        if has_timing_7d or has_7d_activity:
            mode = "timing" if has_timing_7d else "rhythm"
            dur_sub = f"近 30 日：{dur30_text}" if s30["closed_duration_status"] == "data" else "本期无闭合时段"
            comp_parts = []
            if s7["completion_partial_count"]:
                comp_parts.append(f"部分 {s7['completion_partial_count']}")
            comp_parts.extend([f"未做 {s7['completion_incomplete_count']}", f"未知 {s7['completion_unknown_count']}"])
            if s7["completion_not_applicable_count"]:
                comp_parts.append(f"偶发 {s7['completion_not_applicable_count']}")
            trusted = s7["evidence_confirmed_count"] + s7["evidence_verified_count"]
            trusted_label = "近 7 日确认/核验" if s7["evidence_verified_count"] else "近 7 日已确认"
            ev_sub = f"未核验 {s7['evidence_unverified_count']} · 未知 {s7['evidence_unknown_count']}"

            kpi_columns = [
                kpi_card(
                    "近 7 日已记录时长",
                    duration_kpi_tokens(s7["closed_duration_status"], s7["closed_minutes"], color=PINE),
                    dur_sub,
                    emoji="⏱️",
                    color="brown_background" if has_timing_7d else "gray_background",
                ),
                kpi_card(
                    "近 7 日活动记录",
                    [kpi_number(str(s7["activity_count"]), color=CHARCOAL), text(" 条", color="gray")],
                    f"近 30 日共 {s30['activity_count']} 条",
                    emoji="📝",
                ),
                kpi_card(
                    "近 7 日明确完成",
                    [kpi_number(str(s7["completion_complete_count"]), color=PINE), text(" 条", color="gray")],
                    " · ".join(comp_parts),
                    emoji="🎯",
                ),
                kpi_card(
                    trusted_label,
                    [kpi_number(str(trusted), color=CHARCOAL), text(" 条", color="gray")],
                    ev_sub,
                    emoji="🛡️",
                ),
            ]
        else:
            mode = "overview_30d" if has_30d_activity else "rhythm"
            c30_parts = []
            if s30["completion_partial_count"]:
                c30_parts.append(f"部分 {s30['completion_partial_count']}")
            c30_parts.extend([f"未做 {s30['completion_incomplete_count']}", f"未知 {s30['completion_unknown_count']}"])
            if s30["completion_not_applicable_count"]:
                c30_parts.append(f"偶发 {s30['completion_not_applicable_count']}")
            kpi_columns = [
                kpi_card(
                    "近 30 日活动总计",
                    [kpi_number(str(s30["activity_count"]), color=PINE), text(" 条", color="gray")],
                    f"窗口 {window_span(s30, zone)}",
                    emoji="📝",
                    color="brown_background" if has_30d_activity else "gray_background",
                ),
                kpi_card(
                    "近 30 日明确完成",
                    [kpi_number(str(s30["completion_complete_count"]), color=PINE), text(" 条", color="gray")],
                    " · ".join(c30_parts),
                    emoji="🎯",
                ),
                kpi_card(
                    "近 7 日活动记录",
                    [kpi_number("0", color=STONE), text(" 条", color="gray")],
                    f"{window_span(s7, zone)} 暂无新记录",
                    emoji="📅",
                ),
                kpi_card(
                    "近 30 日已记录时长",
                    duration_kpi_tokens(s30["closed_duration_status"], s30["closed_minutes"],
                                        color=PINE if has_timing_30d else STONE),
                    f"近 7 日：{dur7_text}" if s30["closed_duration_status"] == "data" else "本期无闭合计时",
                    emoji="⏱️",
                ),
            ]
        blocks.append(column_list_block(kpi_columns))

    # Main 2-column editorial split (60% / 40%)
    left_children = []
    if s7 and s30 and daily_7d:
        if has_timing_7d:
            left_children.append(section_label("DURATION TREND", "近 7 日时长趋势"))
            left_children.append(mermaid_duration_chart(daily_7d))
            left_children.append(paragraph_block([
                text("按日闭合时长汇总（分钟）· 含今日截至点 · 重叠计时累加", color="gray"),
            ]))
        elif has_7d_activity:
            left_children.append(section_label("WEEKLY RHYTHM", "近 7 日活动节律"))
            lines = []
            for idx, day in enumerate(daily_7d):
                if idx:
                    lines.append(text("\n"))
                lines.append(text(f"{short_date(day['date'], incomplete=day['incomplete']):<8} ", code=True))
                lines.append(text(day_rhythm_summary(day)))
            lines.append(text("\n\n🟩 完成   ▫ 未做   ○ 未知   ⬜ 偶发动态", color="gray"))
            left_children.append(callout_block(lines, emoji="📅", color="gray_background"))
        elif has_30d_activity:
            left_children.append(section_label("30-DAY DISTRIBUTION", "近 30 日活动状态分布"))
            left_children.append(mermaid_status_pie(s30, "近 30 日活动分布"))
            left_children.append(paragraph_block([
                text(f"近 7 日（{window_span(s7, zone)}）暂无新记录，自动展示近 30 日分布；有新记录入库后自动切换回近 7 日趋势。",
                     color="gray"),
            ]))
        else:
            left_children.append(section_label("WEEKLY RHYTHM", "近期节律"))
            left_children.append(callout_block([
                text("近 30 日暂无活动与计时记录。\n", bold=True),
                text("在 ChatGPT 中用自然语言记下今日进展，本机同步后将自动呈现趋势与节律。", color="gray"),
            ], emoji="🌱", color="gray_background"))
    else:
        left_children.append(section_label("SUMMARY", "汇总状态"))
        left_children.append(callout_block([
            text("当前统计已暂停，启用 summary_approved 并添加获批模块后显示趋势与分布。", color="gray"),
        ], emoji="ℹ️", color="gray_background"))

    right_children = [section_label("MODULES", f"获批模块（{len(modules)}）" if modules else "获批模块")]
    ordered = order_modules(modules)
    if ordered:
        mod_lines = []
        for idx, (node, depth) in enumerate(ordered[:MAX_MODULE_LINES]):
            if idx:
                mod_lines.append(text("\n"))
            indent = "\u00a0\u00a0\u00a0" * depth + ("└ " if depth else "")
            active_state = node["module_state"] == "active"
            dot = "● " if active_state else "○ "
            suffix = STATE_SUFFIX.get(node["module_state"], "")
            mod_lines.append(text(indent, color="gray"))
            mod_lines.append(text(dot, color="green" if active_state else "gray"))
            mod_lines.append(text(node["title"], bold=(depth == 0 and active_state),
                                  color="default" if active_state else "gray"))
            if suffix:
                mod_lines.append(text(suffix, color="gray"))
        if len(ordered) > MAX_MODULE_LINES:
            mod_lines.append(text(f"\n其余 {len(ordered) - MAX_MODULE_LINES} 个模块见后台 Modules 表。", color="gray"))
        right_children.append(callout_block(mod_lines, emoji="🗂️", color="gray_background"))
    else:
        right_children.append(callout_block([text("暂无获批展示模块。", color="gray")],
                                            emoji="🗂️", color="gray_background"))

    if s30:
        dur30 = format_duration(s30["closed_duration_status"], s30["closed_minutes"])
        bar = completion_bar(s30["completion_complete_count"], s30["completion_incomplete_count"],
                             s30["completion_partial_count"])
        summary_lines = [text("近 30 日节奏\n", bold=True)]
        if bar:
            summary_lines.extend([text(bar, code=True), text("\n")])
        summary_lines.append(text(f"已记录时长：{dur30}  ·  活动 {s30['activity_count']} 条\n", color="gray"))
        c30 = [f"完成 {s30['completion_complete_count']}"]
        if s30["completion_partial_count"]:
            c30.append(f"部分 {s30['completion_partial_count']}")
        c30.extend([
            f"未做 {s30['completion_incomplete_count']}",
            f"未知 {s30['completion_unknown_count']}",
        ])
        if s30["completion_not_applicable_count"]:
            c30.append(f"偶发 {s30['completion_not_applicable_count']}")
        summary_lines.append(text(" · ".join(c30), color="gray"))
        right_children.append(callout_block(summary_lines, emoji="🗓️", color="brown_background"))

    blocks.append(column_list_block([
        column_block(left_children, width_ratio=0.60),
        column_block(right_children, width_ratio=0.40),
    ]))

    if s7 and daily_7d:
        has_any_7d = any(day["activity_count"] > 0 or day["closed_status"] == "data" for day in daily_7d)
        if has_any_7d:
            rows = []
            for day in daily_7d:
                dur = format_duration(day["closed_status"], day["closed_minutes"],
                                      microseconds=day["closed_microseconds"])
                comp = f"{day['complete']} / {day['incomplete_count']} / {day['unknown']}"
                if day["not_applicable"]:
                    comp += f"（偶发 {day['not_applicable']}）"
                rows.append([
                    short_date(day["date"], incomplete=day["incomplete"]),
                    day_rhythm_symbol(day),
                    dur,
                    f"{day['activity_count']} 条" if day["activity_count"] else "0",
                    comp,
                ])
            blocks.append(table_block(["日期", "节律", "已记录时长", "活动数", "完成 / 未做 / 未知"], rows))
        else:
            empty_lines = [
                paragraph_block([
                    text(f"{short_date(day['date'], incomplete=day['incomplete'])}  ", code=True),
                    text("○ 暂无记录（未知）", color="gray"),
                ])
                for day in daily_7d
            ]
            blocks.append(toggle_block(f"近 7 日逐日明细 · {window_span(s7, zone)} 暂无记录", empty_lines))

    audit_children = []
    if s7 and s30:
        audit_children.append(paragraph_block([
            text("近 7 日证据：", bold=True),
            text(f"已确认 {s7['evidence_confirmed_count']} · 已核验 {s7['evidence_verified_count']} · "
                 f"未核验 {s7['evidence_unverified_count']} · 未知 {s7['evidence_unknown_count']}"),
        ]))
        audit_children.append(paragraph_block([
            text("近 30 日证据：", bold=True),
            text(f"已确认 {s30['evidence_confirmed_count']} · 已核验 {s30['evidence_verified_count']} · "
                 f"未核验 {s30['evidence_unverified_count']} · 未知 {s30['evidence_unknown_count']}"),
        ]))
    audit_children.append(paragraph_block([
        text("同步批次：", bold=True),
        text(projection.snapshot_id, code=True),
        text(f" · 生成于 {generated_local:%Y/%m/%d %H:%M} ({tz_name})", color="gray"),
    ]))
    audit_children.append(paragraph_block([
        text("白名单边界：仅同步获批模块的脱敏汇总与按日计数，不含自由文本、原始事件标题与敏感分支。缺失反馈记为未知，不推断失败。",
             color="gray"),
    ]))
    blocks.append(toggle_block("数据审计与同步说明 · 四档证据 · 本地 SQLite", audit_children))
    blocks.append(divider_block())

    return {
        "mode": mode,
        "stale": stale,
        "icon": DASHBOARD_ICON,
        "block_count": len(blocks),
        "blocks": blocks,
    }


def chunk_rich_text(content, chunk_size=1800):
    return [text(content[i:i + chunk_size]) for i in range(0, max(len(content), 1), chunk_size)]


def widget_snapshot_block(projection, *, snapshot=None):
    """Single JSON code block stored inside the private backend vault sub-page."""
    raw = (projection.matrix_30d if snapshot is None else canonical(snapshot)).decode("utf-8")
    return {
        "object": "block",
        "type": "code",
        "code": {"rich_text": chunk_rich_text(raw), "language": "json"},
    }


def render_embed_dashboard_blocks(projection, embed_url, *, timezone_name=None):
    """Minimal T1 dashboard layout: responsive /embed widget + collapsed audit drawer."""
    preview = projection.preview()
    summaries = {row["source_id"]: row for row in preview[SUMMARY]}
    s7 = summaries.get("summary:7d")
    s30 = summaries.get("summary:30d")
    tz_name = s7["timezone"] if s7 else (timezone_name or "UTC")
    zone = ZoneInfo(tz_name)
    generated_local = timestamp(projection.generated_at).astimezone(zone)

    audit_children = []
    if s7 and s30:
        audit_children.append(paragraph_block([
            text("近 7 日证据：", bold=True),
            text(f"已确认 {s7['evidence_confirmed_count']} · 已核验 {s7['evidence_verified_count']} · "
                 f"未核验 {s7['evidence_unverified_count']} · 未知 {s7['evidence_unknown_count']}"),
        ]))
        audit_children.append(paragraph_block([
            text("近 30 日证据：", bold=True),
            text(f"已确认 {s30['evidence_confirmed_count']} · 已核验 {s30['evidence_verified_count']} · "
                 f"未核验 {s30['evidence_unverified_count']} · 未知 {s30['evidence_unknown_count']}"),
        ]))
    audit_children.append(paragraph_block([
        text("同步批次：", bold=True),
        text(projection.snapshot_id),
        text(f" · 生成于 {generated_local:%Y/%m/%d %H:%M} ({tz_name})", color="gray"),
    ]))
    audit_children.append(paragraph_block([
        text("白名单边界：仅同步获批模块的脱敏汇总与按日状态，不含自由文本、原始事件标题与敏感分支。", color="gray"),
    ]))

    blocks = [
        {"object": "block", "type": "embed", "embed": {"url": embed_url}},
        toggle_block("数据审计与同步说明 · 四档证据 · 本地 SQLite", audit_children),
        divider_block(),
    ]
    return {
        "mode": "embed",
        "stale": False,
        "icon": DASHBOARD_ICON,
        "block_count": len(blocks),
        "blocks": blocks,
    }


WORKFLOW_VERSION = "dailytrack-notion-workflow/v1"
WORKFLOW_TEMPLATES = {
    "project": "项目记录入口",
    "morning": "晨间行动卡",
    "evening": "晚间表单与提交",
    "friday": "周五复盘",
    "planning": "弹性计划与重点回执",
}
WORKFLOW_SLOTS = {
    "development": "个人发展",
    "english": "英语",
    "exercise": "运动",
    "voice": "声音练习",
}


def build_prompt(path, config, *, template="project", enable_writes=False, config_path=None):
    """Render one workflow template using only the approved configuration and route aliases."""
    if template not in WORKFLOW_TEMPLATES:
        raise ContractError("VALIDATION_ERROR", "Unknown Notion workflow template")
    if enable_writes and (template not in ("project", "evening", "planning") or not config.live_enabled or not config.inbox):
        raise ContractError("VALIDATION_ERROR", "Write templates require project, evening or planning and an enabled Inbox")
    modules = None
    if path is not None and path.is_file():
        with closing(storage.connect(path, readonly=True)) as conn:
            conn.execute("BEGIN")
            storage.check_version(conn)
            modules = service.read_modules(conn)
    if enable_writes and modules is None:
        raise ContractError("NOTION_DISABLED", "Verify write routes against an initialized local store first")

    inbox = config.inbox
    routes = [
        {"route_key": key, "alias": alias, "timezone": route.timezone, "confirmer_alias": route.confirmer_alias}
        for key, route, alias in (active_routes(inbox, config.scope, modules) if inbox and modules is not None else ())
    ]
    promote = bool(inbox and inbox.auto_promote)
    if enable_writes and not routes and (template == "planning" or not promote):
        raise ContractError("NOTION_DISABLED", "No active non-sensitive Inbox route is available")
    by_key = {route["route_key"]: route for route in routes}
    fallback = next((key for key in (inbox.fallback_route, "life") if key in by_key), None) if inbox else None
    destination = config.destination
    inbox_id = inbox.data_source_id if inbox else None
    summary_id = destination.summary_data_source_id if destination else None
    advice_id = destination.advice_data_source_id if destination else None
    widget_state_id = destination.widget_state_page_id if destination else None
    timezone = config.scope.timezone
    workflow = config.workflow
    morning = workflow.morning_at or "<MORNING_TIME>"
    evening = workflow.evening_at or "<EVENING_TIME>"
    slots = {}
    for key, label in WORKFLOW_SLOTS.items():
        route = by_key.get(workflow.main_routes.get(key))
        slots[key] = f"{route['alias']}（{route['route_key']}）" if route else f"{label}〈未配置路由〉"
    optional = [by_key[key]["alias"] for key in workflow.optional_routes if key in by_key]
    optional_label = "、".join(optional) or "按配置的其他可选方向"

    lines = [
        f"# DailyTrack · {WORKFLOW_TEMPLATES[template]}",
        "",
        f"工作流契约 {WORKFLOW_VERSION}（docs/NOTION_WORKFLOW.md）。统计时区 {timezone}。",
        "SQLite 保存活动事实。Inbox 暂存。Daily Summary 和 Widget State 为只读投影。Advice 只用于展示。",
        "回复与建议跟随用户语言，协议属性和状态值保持原样。仅使用本模板列出的已批准目的地。",
        "模式：显式启用写入。每次实际提交仍需用户授权。" if enable_writes else
        "模式：只读／预演。可整理回执、查询和回复。提醒、普通讨论与预演均为零写入。",
    ]
    if inbox_id:
        lines.append(f"- Inbox 数据源：{inbox_id}。")
    if summary_id and template != "friday":
        lines.append(f"- Daily Summary 数据源：{summary_id}。")
    if advice_id and template != "friday":
        lines.append(f"- Advice 数据源：{advice_id}。")
    if widget_state_id:
        lines.extend([
            f"- Widget State 页面：{widget_state_id}。用标记为 DAILYTRACK_WIDGET_SNAPSHOT_V1、时区正确且 as_of 最新的有效代码块。",
            "- 已授权路由看 route_map 和 modules[]，逐日证据看 modules[].days：c 完成、p 部分、i 明确未完成、n 仅记录、u 或缺失为未知。快照保留自身 as_of，避免和摘要、Inbox 叠算。",
        ])
    if template in ("project", "evening", "planning") and routes:
        lines.extend(["", "## 已批准的基线路由", "| route_key | 别名 | 时区 |",
                      "| --- | --- | --- |"])
        lines.extend(f"| {r['route_key']} | {r['alias']} | {r['timezone']} |" for r in routes)
    if template == "planning":
        if enable_writes:
            if not (advice_id and widget_state_id and planning.configured_manifest(config, config_path)):
                raise ContractError("NOTION_DISABLED", "Planning writes require a local manifest, Advice and Widget State")
        lines.extend([
            "", "## 本地休息与重点",
            "- 把自然语言解析成统计时区的具体日期、起止日、全天或上午/下午。日期有歧义时先确认。新增连续休息用含首尾的 exceptions；撤销其中一天时拆开原范围，当天恢复周偏好。rest_am 留下午，rest_pm 留上午。",
            "- 每天最多一个核心交付。半日只安排剩余时段的一项短交付；全天休息保留主动发生的真实记录，跳过今日 Advice 和补课任务。明确未排可保存 focus: null。可选项不给重点关联。",
            "- 读取当前清单后预览候选。换重点须新增当天更高 revision、新的随机 UUIDv4 和更晚的实际 issued_at，保留全部旧修订和已有回执。同请求内容未变时复用修订。清单只由指定本机执行者写入。用 planning preview --plan 候选文件 --date 当地日期 检查有效结果；授权后用 planning apply --plan 现有清单 --candidate 候选文件，再回读现有清单的 planning preview。",
            "", "## 当天 Advice 与独立回执",
            "- 每次实际写入按用户授权选一个执行入口。计划仅本机执行者写，Advice 与 Inbox 仅由各自指定的单一提交方写，SQLite、入库回写和 Widget State 仅由本机同步写。无权限、无工具、无有效预览或用户尚未授权时只回显预览和待核对项。",
            "- 发布前读最新有效本地预览。工作/半日且有重点时，Advice 只用 title（与获批脱敏重点标签一致）、target_date（当地 YYYY-MM-DD）、bullets（真实换行，1–5 条脱敏行动）、generated_at（实际 UTC 分钟）。正文留空。按当天 target_date 精确查完分页：零条创建，唯一且内容相同复用、保留生成时间，唯一且不同更新原行，多条或查询不完整暂停。结果不明先查原日期。回读父数据源及四个字段后报告。",
            "- 先核对同日同活动的已入库与待入库行。独立活动写一个 activity.record，用原发生日期、获批 route_key、实际 issued_at、completion_status 和 evidence_status。使用小写 inbox:<UUIDv4>，重试复用原 source_id 和全部输入。旧行已有记录时复用；更正走原本机更正流程。",
            "- 只对用户明确确认的具体交付，从适用规划修订的本机 planning preview 逐字复制 focus.evidence_ref 到可选 rich_text 属性 focus_ref。核对原发生日、修订、实际 confirmed_at 及获批路由。有实际发生时间用 reported 和原 ISO 偏移；仅有日期且用户批准记账约定时用 date_convention 和路由时区当天 22:00；日期未知用 unknown 并留空。无具体确认时留空；普通活动、选做、仅暂存和部分完成均不判重点完成。",
            "- 创建前核对 schema。用单行脱敏 title（1–60 字）、schema_version = 1、command_type = activity.record、真实 UTC 分钟 issued_at。completion_status 为 complete、partial、incomplete、unknown 或空；evidence_status 为 confirmed（填实际确认的 UTC 分钟 confirmed_at）或 unverified（confirmed_at 留空）。command_id、imported_at、error_code 和正文留空，status = 待入库。按 source_id 精确重查并回读。待入库只报告已暂存；核实已入库及 command_id 后才报告成功。旧修订和迟到回执沿原日、原修订核对。",
            "- 同步后检查实际看板的有效投影及截止时间，再报告已显示。明确未做与未知分别报告。缺字段、旧版或过期的投影按旧看板降级。只用获准短标题与行动摘要，原始清单、私人备注和凭据留在本机。",
        ])
        return {
            "inbox_data_source_id": inbox_id, "summary_data_source_id": summary_id,
            "advice_data_source_id": advice_id, "timezone": timezone, "routes": routes,
            "prompt": "\n".join(lines) + "\n",
        }

    lines.extend(["", f"主线依序为 {'、'.join(slots.values())}。可选方向为{optional_label}。"])

    if template in ("project", "morning"):
        lines.extend([
            "", "## 晨卡与引用事实",
            f"- 晨卡时间为 {morning}。按运行日和 {timezone} 精确查询 Advice.target_date，翻完该日结果，使用唯一且字段完整、无冲突的今日卡，以 title 为重点、bullets 为行动。按主线补齐必要动作，较近且经确认的事实优先，已完成事项移出待办。可选方向按需纳入。",
            "- 今日卡缺失、过期、冲突、不可读或无权限时直接生成原版晨卡。晨卡只读并在当前会话回复。周五将复盘附在同一张晨卡。",
            "- Daily Summary 仅作事实参考。summary:7d / summary:30d 各有一条已发布记录才检查 snapshot_id、as_of、generated_at、timezone 和 schema_version 一致。以统计时区标明原截点。跨日标记旧摘要，避免据此推断昨天完成情况。不齐或不一致时显示摘要暂不可用。",
            "- 可从授权 Inbox 读近期 activity.record 补足较近经确认的事实。区分待入库与已入库，排除需核对，不与投影叠加计数。",
        ])
    if template == "project":
        lines.extend([
            "", "## 项目入口",
            "- 回顾、咨询、普通讨论和未明确提交的回执在聊天里处理。提醒、测试和只读预演均不写。同一份回执交一个入口。Dot 接手先查已有结果，保留原回执，避免重填或并行代写。",
            "- 普通打卡、进展汇报和结束复盘均不自动发布。旧版明确不自动同步的回执保留原样。",
        ])
        if enable_writes:
            lines.append("- 用户明确提交后才处理获批活动。已授权同步的晚间提交可同时发布次日建议。单独发布或更新建议需要明确请求。")
    if template == "evening":
        lines.extend([
            "", "## 晚间原地填写",
            f"- {evening} 在原对话按以下六项收一份回执。提醒与未提交的草稿保持零写入，允许留空，避免预选和强制补齐。",
            f"- 首次展示表单或短码表时，按 {timezone} 的运行日标出并锁定原回执日期。用户明确补交某日时用该日。提交时沿用该日期，跨午夜也保持不变。",
            f"  1. {slots['development']}：方向可多选，总状态只选一次。",
            f"  2. {slots['english']}：状态。",
            f"  3. {slots['exercise']}：状态，可选步数、类型和分钟。日常步行与专项训练分别判断。",
            f"  4. {slots['voice']}：状态，可选细节。英语与声音按各自标准判断，声音仅保留获批非敏感活动事实。",
            "  5. 主观剩余精力。",
            "  6. 成果或卡点。摄影等已配置方向可选。",
            "- 支持原生表单时在本会话展示。否则发可直接回复的 1–6 短码表，空白仍可提交。无原生按钮时用明确的文字提交，不使用假按钮或外跳页面。",
        ])
        if enable_writes:
            lines.extend([
                '- 把真实按钮命名为「提交并同步到看板」。文字回退用「提交并同步到看板」加实际填写内容。按钮或文字均需用户实际提交，才发出下一轮授权消息。',
                "- 下一轮消息自包含。只有实际提交时按以下结构填充，附上本模板末尾的获批写入规则和路由映射，即使下一轮未继承任务配置也能执行。缺少日期、授权或目标时先核对，保持零写入。",
                "  - 提交并同步到看板。本次启用写入，我授权将以下回执同步到下列目的地。",
                f"  - 统计时区：{timezone}。原回执日期：<YYYY-MM-DD>。实际填写：<只填已填写项>。",
                f"  - 已批准目的地：Inbox {inbox_id}。" +
                (f"Advice {advice_id}。建议目标日为原回执日期次日。" if advice_id else "Advice 未配置。"),
                "  - 先按原回执日期分页核对待入库和已入库。重试保持 source_id 和 issued_at。按行核对后分开回报活动和建议结果。",
                "- 分开执行 Inbox 暂存及 Advice 发布。一个失败不抹掉另一个已核实的结果。工具缺失、权限不足或结果不明时保留原回执，据实逐项报告，交给 Dot 时先核对已有结果。",
            ])
        else:
            lines.append("- 收到明确提交时，回显收到的日期和已填字段以及预演的两项结果。保留原回执，等待具备对应权限的入口处理。")

    if template == "friday":
        lines.extend([
            "", "## 周五晨卡附段",
            f"- 用 {timezone} 的周五本地日期确定窗口：上周五 00:00（含）至本周五 00:00（不含），共七个完整自然日。排除本周五。按本地日历算边界，不能用 168 小时滚动窗口代替。非周五保持原晨卡。",
            "- 用该窗口的逐日已确认事实和授权 Inbox。对 Inbox 分页到结束，仅取 activity.record，以 occurred_at 的偏移换算到配置时区后筛选实际发生日，区分待入库与已入库。排除需核对和未知发生日。后补但发生在窗口内的活动仍可纳入。若查询未完成，说明证据缺口。允许引用有覆盖的 Widget State 逐日状态，不用滚动摘要或看板近期流水反推该窗口。",
            "- 按主线总结成果、缺口、一个主要阻碍、下周重点和至多一个流程调整。缺反馈记未知、分母不可靠时省略完成率。用已有回执完成复盘，无需另填。",
            "- 新主题候选只从窗口内分页核对的 Inbox 脱敏标题（含 [主题]）找。可提议新模块。模块和旧记录迁移分别待用户确认。本段只读，作为周五晨卡的一部分且无额外提醒或 Advice 发布。",
        ])

    if enable_writes:
        lines.extend([
            "", "## 授权后的 Inbox 写入",
            "- 写入前核对获批目标的 schema。创建 Inbox 或 Advice 行使用 parent.data_source_id，业务字段放在 properties，正文留空。用页面 ID 回读目标与字段。",
            "- 只记录实际活动或明确反馈。同一事实一行。同日分页检查待入库与已入库，用回执日期、活动和路由核对。白天已记复用，细项已覆盖时省略总项。多选方向且只有一个总状态时只记一条上级总项。有独立证据的不同活动可同日共存。冲突或归属不明只暂停该项，更正走已有更正路径。",
            "- 优先最具体的已批准活跃路由，归属清楚时可用已批准上级。实时路由不可读时使用获批基线。未核实的路由保持待确认。常规非敏感新主题须经明确授权后才可暂挂" +
            (f"当前兜底 {fallback}，使用统一 [主题] 前缀并计入该路由。" if fallback else
             "明确获批的实时兜底路由。无此路由时保留原回执。"),
            "- 填 title（1–60 字单行脱敏短标题）、schema_version = 1、command_type = activity.record、已批准 route_key。正文留空。新活动各用一个随机小写 inbox:<UUIDv4>。重试保留 source_id 和 issued_at，结果不明先按原 ID 查完分页。issued_at 是实际发起的 UTC 分钟时间。",
            "- 有真实发生时刻用 reported 和带原偏移的 occurred_at。只有原回执日期且获准采用记账约定时用路由时区当天 22:00 的 date_convention，跨午夜仍沿用原日期。发生日未知保留 unknown 和空 occurred_at。",
            "- completion_status 使用 complete、partial、incomplete 或 unknown。不适用可空。空白不造活动，跳过保留原义。精力、备注及无字段的数值留在原回执，概数保留原意。确认且实际确认时间已知才写 confirmed 和 confirmed_at（UTC 分钟），否则 unverified 和空 confirmed_at。证据状态与提交授权分别判断。",
            "- 写 status = 待入库，command_id、imported_at、error_code 留空。回读后按行报告：待入库为已暂存，已入库才称已入库。未核实或缺权限据实报告。敏感信息、原始笔记、精力和医疗细节留在原回执。",
        ])
        if promote:
            lines.extend([
                "", "## 模块提升",
                "- 仅在单独提出模块调整时查候选，普通回执不扫描历史。先单独确认模块名、父级和新 route_key，再单独确认是否迁移历史。只建模块时 migrate_source_ids 留空。迁移仅用已授权的已入库活动 source_id（最多 100 个），会替换本地活动 ID 并移除旧修订。",
                "- migrate_source_ids 用逗号或换行分隔。长文本分成每段不超过 2000 字符的普通文本。",
                "- 核对 Inbox 支持 module.promote 后创建一次。title 为脱敏模块名，route_key 为未使用的小写代号（字母开头，限 a–z、0–9、下划线和连字符，最长 48 字符），parent_route_key 可空。schema_version = 1，另发 source_id 和 UTC 分钟 issued_at，evidence_status = confirmed，填实际 confirmed_at。发生时间、发生依据、完成和成功结果字段均留空，status = 待入库。用页面 ID 回读。",
                "- 同批暂存例外：回读确认该路由唯一的提升命令处于待入库或已入库时，可按新路由暂存后续授权活动。活动 issued_at 必须严格晚于提升命令，同一分钟等下一分钟。逐行验收两条命令。would_promote 或批次 complete 不能证明新路由已注册。提升需核对时停止向该路由写入。",
            ])
        if advice_id:
            lines.extend([
                "", "## 授权后的 Advice 发布",
                "- 晚间提交的 target_date 为原回执日期次日（按配置时区的自然日）。已过期的补填只处理合格活动。证据或用户重点不足时保留回执。普通复盘无自动发布。项目入口收到独立明确的建议发布请求时使用已授权目标日。依据仅取已确认事实、当前回执和用户重点。避免把已完成事项列为待办。",
                "- 只用四个属性。title（title）是一个脱敏重点。target_date（rich_text）为 YYYY-MM-DD。bullets（rich_text）用真实换行写 1–5 条脱敏可执行动作。generated_at（date）为实际生成 UTC 分钟，扁平日期工具用 date:generated_at:start 和 date:generated_at:is_datetime=1。页面正文留空。",
                "- 按 target_date 精确查询并完整分页。唯一同日卡内容相同则复用，保留 generated_at。唯一同日卡内容不同则更新原卡并刷新 generated_at。没有才用该数据源作父级创建，多条冲突停下。写入属性，结果不明按同日卡查核后再决定。回读核对父数据源和四个字段，成功称建议已写入并核对。是否已显示以看板实际查看为准，次日卡不会立即替换当天有效卡。",
            ])

    return {
        "inbox_data_source_id": inbox_id,
        "summary_data_source_id": summary_id,
        "advice_data_source_id": advice_id,
        "timezone": timezone,
        "routes": routes,
        "prompt": "\n".join(lines) + "\n",
    }
