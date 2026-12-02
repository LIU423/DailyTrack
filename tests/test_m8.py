"""Offline report acceptance with temporary synthetic records."""

import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from life_os import analytics, dashboard, storage
from test_m3 import activity, confirmation, definitions, metric, mutate, submit
from test_m7 import record_session, start_session


AS_OF = "2026-11-18T18:00:00+08:00"
ZONE = "Asia/Shanghai"
LONG_NAME = "阅读与文献笔记 · " + "中文长模块名称测试" * 5 + '<img src=x onerror="alert(1)"> &'


def build_fixture(directory, *, reading_name=LONG_NAME):
    db = directory / "life-os.sqlite3"
    storage.initialize(db)
    names = {"writing": "写作", "reading": reading_name, "zero": "零时长", "empty": "空模块"}
    ids = {key: mutate(db, "create", name=name, parent_id=None)["id"] for key, name in names.items()}
    configs = {}
    for key, label in (("writing", "写作笔记"), ("reading", "文献阅读")):
        config = definitions()
        config["event_types"][0]["name"] = label
        mutate(db, "configure", module_id=ids[key], config=config)
        configs[key] = config
    writing = db, None, ids["writing"], configs["writing"]
    reading = db, None, ids["reading"], configs["reading"]
    record_session(writing, [
        ("2026-11-12T09:00:00+08:00", "2026-11-12T09:15:00+08:00"),
        ("2026-11-14T09:00:00+08:00", "2026-11-14T09:10:00+08:00"),
        ("2026-11-18T17:00:00+08:00", "2026-11-18T17:20:00+08:00"),
    ], title="整理写作提纲", evidence_status="confirmed", confirmation=confirmation())
    start_session(reading, "2026-11-18T17:30:00+08:00", title="阅读参考文献")
    record_session(reading, [("2026-11-08T10:00:00+08:00", "2026-11-08T11:00:00+08:00")], title="通读一篇论文")
    zero = "2026-11-16T09:00:00+08:00"
    record_session((db, None, ids["zero"], None), [(zero, zero)], title="试记一次计时")
    mutate(db, "archive", module_id=ids["zero"])
    submit(db, activity(writing, occurred_at="2026-11-18T16:00:00+08:00",
                        evidence_status="confirmed", confirmation=confirmation(), completion_status="complete"))
    submit(db, activity(writing, occurred_at="2026-11-14T12:00:00+08:00", completion_status="incomplete"))
    submit(db, activity(writing, evidence_status="confirmed", confirmation=confirmation()))
    unverified = activity(reading, occurred_at="2026-11-18T16:30:00+08:00", evidence_status="unverified")
    unverified["provenance"]["source_ref"] = "synthetic:reading"
    submit(db, unverified)
    submit(db, activity(reading, occurred_at="2026-11-08T12:30:00+08:00"))
    return db, ids


def cli(directory, *args):
    return subprocess.run(
        [sys.executable, "-m", "life_os", "--json", *args],
        capture_output=True, encoding="utf-8", timeout=20,
        env={**os.environ, "LIFE_OS_DATA_DIR": str(directory), "LIFE_OS_TIMEZONE": ZONE},
    )


def payload_for(html):
    scripts = re.findall(r'<script type="application/json" id="dailytrack-data">(.*?)</script>', html, re.DOTALL)
    assert len(scripts) == 1 and "<" not in scripts[0]
    return json.loads(scripts[0])


def assert_summary(view, totals):
    activities, sessions = totals["activities"], totals["sessions"]
    for kind in ("closed", "provisional"):
        assert view[kind + "_status"] == sessions[kind + "_status"]
        assert view[kind + "_microseconds"] == sessions[kind + "_microseconds"]
    for row, day in zip(view["daily"], sessions["daily"], strict=True):
        assert row["date"] == day["date"]
        assert row["closed_microseconds"] == day["closed_microseconds"]
        assert row["has_data"] == (day["closed_status"] == "data")
    assert view["session_count"] == sessions["record_count"]
    assert view["activity_count"] == activities["record_count"]
    assert view["unknown_time"] == activities["coverage"]["exclusions"]["unknown_time"]
    assert view["completion_counts"] == activities["completion_counts"]
    for kind, summary in (("sessions", sessions), ("activities", activities)):
        assert view["evidence"][kind] == summary["coverage"]["included_evidence_counts"]


def test_report_cli_views_equal_m7_and_preserve_store(tmp_path):
    db, ids = build_fixture(tmp_path)
    before = db.read_bytes()
    output = tmp_path / "synthetic.html"
    response = cli(tmp_path, "report", "html", str(output), "--as-of", AS_OF)
    assert response.returncode == 0, response.stderr
    result = json.loads(response.stdout)["result"]
    assert result["destination"] == str(output)
    assert result["as_of"] == "2026-11-18T10:00:00Z"
    html = output.read_text(encoding="utf-8")
    assert '<body data-report-state="rendered">' in html
    assert not re.search(r'@@(report_state|options|data_json)\b', html)
    assert "default-src 'none'" in html
    assert '<details id="audit-drawer"' in html
    assert '<ol id="timeline"' in html
    assert 'data-kind="session"' in html and 'data-kind="activity"' in html
    data = payload_for(html)
    generated_label = datetime.fromisoformat(result["generated_at"]).astimezone(ZoneInfo(ZONE)).strftime("%Y/%m/%d %H:%M")
    assert data["generated_at"] == result["generated_at"]
    assert data["generated_label"] == generated_label
    assert "<img src=x" not in html and escape(LONG_NAME) in html
    assert str(db) not in html
    assert any(module["name"] == LONG_NAME for module in data["modules"])
    window = data["periods"]["7"]["window"]
    assert (window["start_at"], window["start_label"]) == ("2026-11-11T16:00:00Z", "2026/11/12")
    assert (window["end_at"], window["end_label"]) == ("2026-11-18T10:00:00Z", "11/18")
    assert data["periods"]["30"]["window"]["start_at"] == "2026-10-19T16:00:00Z"
    for days in (7, 30):
        period = data["periods"][str(days)]
        for module in ("all", *ids.values()):
            flags = () if module == "all" else ("--module-id", module)
            m7 = cli(tmp_path, "analytics", "report", "--days", str(days), "--as-of", AS_OF, *flags)
            assert m7.returncode == 0, m7.stderr
            totals = json.loads(m7.stdout)["result"]["totals"]
            activities, sessions = totals["activities"], totals["sessions"]
            for kind, result in (("sessions", sessions), ("activities", activities)):
                assert "records" not in result
                rows = period["records"][kind]
                count = len(rows) if module == "all" else sum(r["module_id"] == module for r in rows)
                assert count == result["record_count"]
            view = period["scopes"][module]
            assert_summary(view, totals)
            closed = sessions["closed_minutes"].removesuffix(".00")
            provisional = sessions["provisional_minutes"].removesuffix(".00")
            assert view["closed_text"] == (f"{closed} 分钟" if sessions["closed_status"] == "data" else "—")
            expected_provisional = f"进行中暂计 {provisional} 分钟" if sessions["provisional_status"] == "data" else ""
            assert view["provisional_text"] == expected_provisional
            assert any(d["has_data"] and d["closed_microseconds"] == 0 for d in view["daily"]) == (module in ("all", ids["zero"]))
            assert view["daily"][-1]["incomplete"] and not any(d["incomplete"] for d in view["daily"][:-1])
    assert db.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["life-os.sqlite3", "synthetic.html"]


def test_record_details_show_clipped_intervals_and_pinned_event_name(tmp_path):
    db = tmp_path / "life-os.sqlite3"
    storage.initialize(db)
    mid = mutate(db, "create", name="合成模块", parent_id=None)["id"]
    config = definitions()
    original_name = "旧定义 <b>示例</b>"
    note = '<!--<script> 备注 </sCrIpT><img src=x onerror="alert(1)">'
    config["event_types"][0]["name"] = original_name
    config["event_types"][0]["fields"].append({"name": "note", "value_type": "text", "required": False})
    mutate(db, "configure", module_id=mid, config=config)
    world = db, None, mid, config
    request = activity(world, occurred_at="2026-11-12T08:00:00+08:00", completion_status="unknown")
    request["payload"]["fields"]["note"] = note
    submit(db, request)
    submit(db, activity(world))
    config["event_types"][0]["name"] = "新定义"
    mutate(db, "configure", module_id=mid, config=config)
    record_session(world, [
        ("2026-11-11T23:45:00+08:00", "2026-11-12T00:15:00+08:00"),
        ("2026-11-18T17:30:00+08:00", "2026-11-18T18:30:00+08:00"),
    ], title="跨窗口 <b>计时</b>")
    start_session(world, "2026-11-18T17:45:00+08:00", title="进行中")

    output = tmp_path / "details.html"
    dashboard.write_report(db, output, timezone_name=ZONE, as_of=AS_OF)
    html = output.read_text(encoding="utf-8")
    records = payload_for(html)["periods"]["7"]["records"]
    entry, = records["activities"]
    assert entry["title"] == original_name and entry["note"] == note
    assert entry["completion_status"] == "unknown" and entry["state_label"] == "未知"
    assert note not in html and "合成记录" not in html
    assert len(records["sessions"]) == 2
    closed, running = (next(r for r in records["sessions"] if r["workflow_status"] == status)
                       for status in ("ended", "running"))
    assert closed["title"] == "跨窗口 <b>计时</b>"
    assert closed["duration_text"] == "已记录 45 分钟" and running["duration_text"] == "暂计 15 分钟"
    assert closed["intervals"][0]["start_iso"] == "2026-11-11T16:00:00Z"
    assert closed["intervals"][0]["text"] == "11/12 00:00 至 00:15"
    assert closed["intervals"][1]["end_iso"] == "2026-11-18T10:00:00Z"
    assert closed["intervals"][1]["text"] == "11/18 17:30 至 18:00"
    assert closed["dates"] == ["2026-11-12", "2026-11-18"]


def test_short_duration_uses_exact_microseconds_and_aggregates_before_display(tmp_path):
    db = tmp_path / "life-os.sqlite3"
    storage.initialize(db)
    ids = {name: mutate(db, "create", name=name, parent_id=None)["id"]
           for name in ("短时段", "不到一分钟", "恰好一分钟", "仅暂计")}
    short = db, None, ids["短时段"], None
    record_session(short, [
        ("2026-11-15T09:00:00+08:00", "2026-11-15T09:00:30+08:00"),
        ("2026-11-16T09:00:00+08:00", "2026-11-16T09:00:30+08:00"),
    ])
    record_session((db, None, ids["不到一分钟"], None), [
        ("2026-11-18T09:00:00+08:00", "2026-11-18T09:00:59.999999+08:00"),
    ])
    record_session((db, None, ids["恰好一分钟"], None), [
        ("2026-11-18T09:00:00+08:00", "2026-11-18T09:01:00+08:00"),
    ])
    start_session((db, None, ids["仅暂计"], None), "2026-11-18T17:59:00.000001+08:00")
    output = tmp_path / "short.html"
    dashboard.write_report(db, output, timezone_name=ZONE, as_of=AS_OF)
    periods = payload_for(output.read_text(encoding="utf-8"))["periods"]
    week = periods["7"]["scopes"]
    assert [d["minutes_short"] for d in week[ids["短时段"]]["daily"] if d["has_data"]] == ["<1", "<1"]
    assert periods["30"]["scopes"][ids["短时段"]]["closed_text"] == "1 分钟"
    assert week[ids["不到一分钟"]]["closed_microseconds"] == 59_999_999
    assert week[ids["不到一分钟"]]["closed_text"] == "不足 1 分钟"
    assert week[ids["恰好一分钟"]]["closed_text"] == "1 分钟"
    only_running = week[ids["仅暂计"]]
    assert only_running["provisional_text"] == "进行中暂计 不足 1 分钟"
    assert only_running["provisional_microseconds"] == 59_999_999 and only_running["closed_text"] == "—"


def test_date_only_window_keeps_cross_year_and_exact_dst_cutoff(tmp_path, monkeypatch):
    db = tmp_path / "life-os.sqlite3"
    storage.initialize(db)
    mid = mutate(db, "create", name="合成时区模块", parent_id=None)["id"]
    config = definitions()
    mutate(db, "configure", module_id=mid, config=config)
    for offset in ("-04:00", "-05:00"):
        submit(db, activity((db, None, mid, config), occurred_at="2026-11-01T01:30:00" + offset))
    monkeypatch.setattr(dashboard.service, "now", lambda: "2026-11-02T16:01:03.870501Z")
    zone = "America/New_York"
    dst = tmp_path / "dst.html"
    dashboard.write_report(db, dst, timezone_name=zone, as_of="2026-11-02T10:00:30.5-05:00")
    data = payload_for(dst.read_text(encoding="utf-8"))
    period = data["periods"]["7"]
    window = period["window"]
    assert (window["start_at"], window["start_label"]) == ("2026-10-27T04:00:00Z", "2026/10/27")
    assert (window["end_at"], window["end_label"]) == ("2026-11-02T15:00:30.500000Z", "11/02")
    assert data["generated_at"] == "2026-11-02T16:01:03.870501Z" and data["generated_label"] == "2026/11/02 11:01"
    assert [(r["occurred_iso"], r["occurred_label"]) for r in period["records"]["activities"]] == [
        ("2026-11-01T06:30:00Z", "11/01 01:30 UTC-0500"),
        ("2026-11-01T05:30:00Z", "11/01 01:30 UTC-0400"),
    ]
    new_year = tmp_path / "new-year.html"
    dashboard.write_report(db, new_year, timezone_name=ZONE, as_of="2026-01-01T08:00:00+08:00")
    window = payload_for(new_year.read_text(encoding="utf-8"))["periods"]["7"]["window"]
    assert window["start_label"] == "2025/12/26" and window["end_label"] == "2026/01/01"


def test_module_tree_preorder_indents_and_matches_m7_subtree(tmp_path):
    db = tmp_path / "life-os.sqlite3"
    storage.initialize(db)
    parent = mutate(db, "create", name="父模块", parent_id=None)["id"]
    child = mutate(db, "create", name="子模块", parent_id=parent)["id"]
    grandchild = mutate(db, "create", name="孙模块", parent_id=child)["id"]
    other = mutate(db, "create", name="独立模块", parent_id=None)["id"]
    for module, start, end in (
        (parent, "09:00:00", "09:00:30"),
        (child, "10:00:00", "10:00:30.300000"),
        (other, "11:00:00", "12:00:00"),
    ):
        record_session((db, None, module, None), [(f"2026-11-18T{start}+08:00", f"2026-11-18T{end}+08:00")])
    config = definitions()
    config["metrics"][1]["max_value"] = None
    mutate(db, "configure", module_id=grandchild, config=config)
    integer = 9_007_199_254_740_993
    submit(db, metric((db, child, grandchild, config), index=1, value=integer, occurred_at="2026-11-18T13:00:00+08:00"))

    output = tmp_path / "tree.html"
    dashboard.write_report(db, output, timezone_name=ZONE, as_of=AS_OF)
    html = output.read_text(encoding="utf-8")
    data = payload_for(html)
    nodes = {m["id"]: m for m in data["modules"]}
    assert (nodes[parent]["depth"], nodes[parent]["subtree_ids"]) == (0, [parent, child, grandchild])
    assert (nodes[child]["parent_id"], nodes[child]["depth"], nodes[child]["subtree_ids"]) == (parent, 1, [child, grandchild])
    assert (nodes[grandchild]["parent_id"], nodes[grandchild]["depth"], nodes[grandchild]["subtree_ids"]) == (child, 2, [grandchild])
    select = html.split('<select id="module"', 1)[1].split("</select>", 1)[0]
    options = dict(re.findall(r'<option value="([^"]+)">([^<]+)</option>', select))
    assert options[parent] == "父模块" and options[child] == "\u00a0\u00a0└ 子模块"
    assert options[grandchild] == "\u00a0\u00a0\u00a0\u00a0└ 孙模块"
    order = list(options)
    assert order[order.index(parent):order.index(parent) + 3] == [parent, child, grandchild]

    for days in (7, 30):
        result = cli(tmp_path, "analytics", "report", "--days", str(days), "--as-of", AS_OF, "--module-id", parent, "--subtree")
        assert result.returncode == 0, result.stderr
        totals = json.loads(result.stdout)["result"]["totals"]
        period = data["periods"][str(days)]
        scope = period["subtree_scopes"][parent]
        assert_summary(scope, totals)
        assert scope["closed_text"] == "1.01 分钟" and scope["daily"][-1]["minutes_short"] == "1.01"
        assert period["scopes"][parent]["closed_text"] == "不足 1 分钟"
        metric_group, = scope["metrics"]
        expected, = totals["metrics"]["groups"]
        assert metric_group["metric_id"] == expected["metric_id"]
        assert metric_group["value"] == expected["aggregate"]["value"] == integer
        assert metric_group["value_text"] == str(integer)


def test_two_periods_share_one_read_only_connection_and_default_cutoff(tmp_path, monkeypatch):
    db, _ = build_fixture(tmp_path)
    connect = analytics.connect
    reads = []

    def observe(path, *, readonly):
        reads.append(readonly)
        return connect(path, readonly=readonly)

    monkeypatch.setattr(analytics, "connect", observe)
    monkeypatch.setattr(dashboard.service, "now", lambda: "2026-11-18T10:00:00Z")
    result = dashboard.write_report(db, tmp_path / "report.html", timezone_name=ZONE, as_of=None)["result"]
    assert result["as_of"] == result["generated_at"] == "2026-11-18T10:00:00Z"
    assert reads == [True]


def test_report_validates_destination_and_never_initializes(tmp_path):
    output = tmp_path / "report.html"
    assert json.loads(cli(tmp_path, "report", "html", str(output)).stdout)["error"]["code"] == "NOT_FOUND"
    assert not list(tmp_path.iterdir())
    db = tmp_path / "life-os.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE prior_schema (id INTEGER)")
        conn.execute("PRAGMA user_version = 1")
    before = db.read_bytes()
    actual = cli(tmp_path, "report", "html", str(output))
    assert json.loads(actual.stdout)["error"]["code"] == "DATABASE_NOT_INITIALIZED"
    assert not output.exists() and db.read_bytes() == before
    actual = cli(tmp_path, "report", "html", str(db))
    assert actual.returncode == 2 and db.read_bytes() == before
    actual = cli(tmp_path, "report", "html", str(tmp_path / "missing" / "report.html"))
    assert actual.returncode == 3
    output.write_text("existing", encoding="utf-8")
    actual = cli(tmp_path, "report", "html", str(output))
    assert json.loads(actual.stdout)["error"]["code"] == "CONFLICT"
    assert output.read_text(encoding="utf-8") == "existing"


def test_report_html_optional_schedule_config_keeps_facts_and_matrix_states(tmp_path):
    db, ids = build_fixture(tmp_path, reading_name="阅读")
    before = db.read_bytes()

    # Without --config: module payload omits 'schedule', HTML includes schedule-aware matrix states and parent rollup.
    plain_html = tmp_path / "plain.html"
    res_plain = cli(tmp_path, "report", "html", str(plain_html), "--as-of", AS_OF)
    assert res_plain.returncode == 0, res_plain.stderr
    plain_text = plain_html.read_text(encoding="utf-8")
    plain_data = payload_for(plain_text)
    assert all("schedule" not in m for m in plain_data["modules"])
    assert "scheduleStateFor" in plain_text
    assert "明确未排" in plain_text and "已排待反馈" in plain_text and "历史无足够信息" in plain_text
    assert "hasC && isRollup" in plain_text

    # With --config: attaches declared schedules to matching modules without mutating SQLite or completion_counts.
    cfg_path = tmp_path / "notion.synthetic.json"
    cfg_path.write_text(json.dumps({
        "scope": {
            "timezone": ZONE,
            "summary_approved": True,
            "summary_module_ids": [ids["writing"], ids["reading"]],
            "directory": {
                ids["writing"]: {
                    "source_id": "module:11111111-1111-4111-8111-111111111111",
                    "alias": "写作",
                    "schedule": {"effective_from": "2026-11-15", "weekdays": [1, 3, 5]},
                },
                ids["empty"]: {
                    "source_id": "module:22222222-2222-4222-8222-222222222222",
                    "alias": "空模块",
                    "schedule": {"effective_from": "2026-11-16", "weekdays": []},
                },
            },
            "sensitive_branch_ids": [],
            "sensitive_history_ids": [],
        },
    }, ensure_ascii=False), encoding="utf-8")

    sched_html = tmp_path / "scheduled.html"
    res_sched = cli(tmp_path, "report", "html", str(sched_html), "--as-of", AS_OF, "--config", str(cfg_path))
    assert res_sched.returncode == 0, res_sched.stderr
    sched_data = payload_for(sched_html.read_text(encoding="utf-8"))
    by_id = {m["id"]: m for m in sched_data["modules"]}
    assert by_id[ids["writing"]]["schedule"] == {"effective_from": "2026-11-15", "weekdays": [1, 3, 5]}
    assert by_id[ids["empty"]]["schedule"] == {"effective_from": "2026-11-16", "weekdays": []}
    assert "schedule" not in by_id[ids["reading"]]
    # Facts and completion counts are byte-for-byte unaffected by display schedules.
    assert sched_data["periods"]["7"]["scopes"]["all"]["completion_counts"] == plain_data["periods"]["7"]["scopes"]["all"]["completion_counts"]
    assert db.read_bytes() == before
