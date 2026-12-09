import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { mergeLiveData, SNAPSHOT_MARKER } from "./core.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const CASES_PATH = path.resolve(__dirname, "..", "examples", "elastic-planning-projection.synthetic.json");

export function loadM12Cases() {
  return JSON.parse(fs.readFileSync(CASES_PATH, "utf-8"));
}

function localDateKey(isoStr, timeZone) {
  const d = new Date(isoStr);
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(d);
  const byType = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return `${byType.year}-${byType.month}-${byType.day}`;
}

function buildRecentDates(timeZone, count, now) {
  const todayKey = localDateKey(now.toISOString(), timeZone);
  const [y, m, d] = todayKey.split("-").map(Number);
  const base = new Date(Date.UTC(y, m - 1, d));
  const out = [];
  for (let i = count - 1; i >= 0; i--) {
    const cur = new Date(base.getTime() - i * 86400000);
    out.push(cur.toISOString().slice(0, 10));
  }
  return out;
}

const SPECIAL_SYNTHETIC_DAYS = {
  "2025-06-27": { m1: "p", m2: "c", m3: "c", m4: "i", m5: "n", min: 35 },
  "2025-06-28": { m1: "c", m2: "c", m3: "c", m4: "c", m5: "u", min: 50 },
  "2025-06-29": { m1: "u", m2: "u", m3: "u", m4: "u", m5: "n", min: null },
  // 2025-06-30 is full rest in fixture, with one voluntarily recorded activity on m3
  "2025-06-30": { m1: "u", m2: "u", m3: "c", m4: "u", m5: "u", min: 25 },
  "2025-07-01": { m1: "u", m2: "u", m3: "u", m4: "u", m5: "u", min: null },
  "2025-07-02": { m1: "c", m2: "i", m3: "p", m4: "i", m5: "n", min: 30 },
  "2025-07-03": { m1: "c", m2: "c", m3: "c", m4: "c", m5: "u", min: 60 },
  "2025-07-04": { m1: "i", m2: "c", m3: "p", m4: "i", m5: "n", min: 20 },
};

const SYNTHETIC_INBOX = [
  {
    title: "合成样例 · 整理一页样例笔记",
    url: "https://www.notion.so/m12-synth-0627",
    status: "已入库",
    route_key: "career",
    occurred_at: "2025-06-27T10:20:00+08:00",
    completion_status: "partial",
  },
  {
    title: "合成样例 · 自主慢跑 25 分钟",
    url: "https://www.notion.so/m12-synth-0630-run",
    status: "已入库",
    route_key: "daily",
    occurred_at: "2025-06-30T18:30:00+08:00",
    completion_status: "complete",
  },
  {
    title: "合成样例 · 英语口语练习 20 分钟",
    url: "https://www.notion.so/m12-synth-0702",
    status: "已入库",
    route_key: "english",
    occurred_at: "2025-07-02T17:00:00+08:00",
    completion_status: "incomplete",
  },
  {
    title: "合成样例 · 发布一页样例简介",
    url: "https://www.notion.so/m12-synth-0703",
    status: "已入库",
    route_key: "career",
    occurred_at: "2025-07-03T17:45:00+08:00",
    completion_status: "complete",
  },
  {
    title: "合成样例 · 晚间复盘记录",
    url: "https://www.notion.so/m12-synth-0704",
    status: "已入库",
    route_key: "life",
    occurred_at: "2025-07-04T18:10:00+08:00",
    completion_status: null,
  },
];

const EXTRA_CASES = {
  unknown_version: {
    case: "unknown_version",
    render_at: "2025-07-03T11:00:00Z",
    use_for_today: false,
    projection: {
      schema_version: 2,
      marker: "DAILYTRACK_ELASTIC_PLANNING_V1",
      timezone: "Asia/Shanghai",
      as_of: "2025-07-03T11:00:00Z",
      date: "2025-07-03",
      day_mode: "work",
      plan_revision: 1,
      focus: {
        delivery_id: "00000000-0000-4000-8000-000000000099",
        label: "未知版本样例交付",
        evidence_ref: "dailytrack:focus:v2:2025-07-03:1:00000000-0000-4000-8000-000000000099",
      },
      focus_status: "complete",
      warnings: [],
    },
  },
  missing_fields: {
    case: "missing_fields",
    render_at: "2025-07-03T11:00:00Z",
    use_for_today: false,
    projection: {
      schema_version: 1,
      marker: "DAILYTRACK_ELASTIC_PLANNING_V1",
      timezone: "Asia/Shanghai",
      date: "2025-07-03",
    },
  },
};

export function buildM12SyntheticPayload(caseName) {
  const cases = loadM12Cases();
  const entry = cases.find((c) => c.case === caseName) || EXTRA_CASES[caseName];
  if (!entry) {
    throw new Error(`Unknown M12 synthetic case: ${caseName}`);
  }
  const isSpecialFallback =
    caseName === "legacy_without_plan_manifest" ||
    caseName === "unknown_version" ||
    caseName === "missing_fields";

  const renderAt = entry.render_at;
  const renderDate = new Date(renderAt);
  const tz = entry.projection?.timezone || "Asia/Shanghai";
  const dates = buildRecentDates(tz, 30, renderDate);
  const today = dates[dates.length - 1];

  const basePatterns = {
    m1: "uuccuicccuucicccuiccuccicuccuc",
    m2: "ucciccuccuuciccuccucuccupcccuu",
    m3: "cccucciccuccciccpcccpccicccppc",
    m4: "uiciuciciuiciciuiiciuucicucicu",
    m5: "ununuunnuununnuunununuununuunu",
  };
  const modules = [
    { source_id: "m1", title: "职业发展", depth: 0, state: "active", since: dates[0], days: {} },
    { source_id: "m2", title: "英语交流", depth: 0, state: "active", since: dates[0], days: {} },
    { source_id: "m3", title: "日常活动", depth: 0, state: "active", since: dates[0], days: {} },
    { source_id: "m4", title: "专项训练", depth: 1, state: "active", since: dates[12], days: {} },
    { source_id: "m5", title: "状态与副线", depth: 0, state: "active", since: dates[0], days: {} },
  ];

  const daily = {};
  for (const d of dates) daily[d] = { c: 0, p: 0, i: 0, u: 0, n: 0, min: null };
  dates.forEach((d, idx) => {
    const special = SPECIAL_SYNTHETIC_DAYS[d];
    if (special && special.min != null) daily[d].min = special.min;
    else if (idx % 4 === 1) daily[d].min = 35;
    for (const m of modules) {
      if (m.since && d < m.since) continue;
      const ch = special ? special[m.source_id] : basePatterns[m.source_id][idx % 30];
      if (ch && ch !== "u") {
        m.days[d] = ch;
        daily[d][ch] += 1;
      }
    }
  });

  let c7 = 0, p7 = 0, i7 = 0, u7 = 0, n7 = 0, min7 = 0;
  let c30 = 0, p30 = 0, i30 = 0, u30 = 0, n30 = 0, min30 = 0;
  dates.forEach((d, idx) => {
    const b = daily[d];
    c30 += b.c; p30 += b.p; i30 += b.i; u30 += b.u; n30 += b.n;
    if (b.min) min30 += b.min;
    if (idx >= dates.length - 7) {
      c7 += b.c; p7 += b.p; i7 += b.i; u7 += b.u; n7 += b.n;
      if (b.min) min7 += b.min;
    }
  });

  const snapAsOf = caseName === "stale_completed_snapshot"
    ? entry.projection.as_of
    : renderAt;

  const snap = {
    marker: SNAPSHOT_MARKER,
    schema_version: 1,
    timezone: tz,
    as_of: snapAsOf,
    summary_7d: { activity: c7 + p7 + i7 + u7 + n7, c: c7, p: p7, i: i7, u: u7, n: n7, min: min7 },
    summary_30d: { activity: c30 + p30 + i30 + u30 + n30, c: c30, p: p30, i: i30, u: u30, n: n30, min: min30 },
    daily,
    modules,
  };

  const renderMs = renderDate.getTime();
  const visibleInbox = SYNTHETIC_INBOX.filter((item) => Date.parse(item.occurred_at) <= renderMs);

  let adviceDate = today;
  if (caseName === "stale_completed_snapshot") {
    adviceDate = "2025-07-03";
  } else if (caseName === "future_plan_preview") {
    adviceDate = "2025-07-03";
  }
  const adviceItems = [
    {
      title: adviceDate === "2025-07-03"
        ? "合成建议 · 聚焦当日核心交付并保持节奏"
        : `合成建议 · ${adviceDate} 轻量推进与记录`,
      target_date: adviceDate,
      bullets: [
        "保持核心目标单一，其余分支留待后续周复盘确认",
        "主动记录的实际活动独立入库并保留在统计与日志中",
      ],
      generated_at: new Date(Date.parse(snapAsOf) - 3600000).toISOString().replace(/:\d{2}\.\d{3}Z$/, ":00.000Z"),
      url: "https://www.notion.so/m12-synth-advice",
    },
  ];

  const payload = mergeLiveData(
    snap,
    visibleInbox,
    { career: "职业发展", english: "英语交流", daily: "日常活动", training: "专项训练", life: "状态与副线" },
    renderDate,
    adviceItems,
  );

  const planningDays = {};
  if (!isSpecialFallback) {
    for (const c of cases) {
      const pr = c.projection;
      if (!pr || pr.day_mode === null) continue;
      const asOfMs = Date.parse(pr.as_of);
      if (!Number.isFinite(asOfMs) || asOfMs > renderMs) continue;
      if (pr.date > today) continue;
      const prev = planningDays[pr.date];
      if (!prev || Date.parse(prev.as_of) <= asOfMs) {
        planningDays[pr.date] = pr;
      }
    }
  }

  return {
    ...payload,
    render_at: renderAt,
    planning: entry.projection,
    planning_days: planningDays,
  };
}
