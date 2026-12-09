/**
 * DailyTrack Standalone PWA App — Core Handler (Zero-dependency Web Standard JS).
 * Runs identically on Cloudflare Workers, Vercel Edge, and local Node 22+.
 *
 * Security & privacy invariants:
 * - Reads ONLY sanitized whitelisted Notion tables (Modules, Daily Summary, Inbox, optional Advice)
 *   plus the sanitized 30-day status matrix snapshot block (aliases + dates + c/p/i/n + durations).
 * - Never touches local SQLite, free-text notes, or sensitive branches.
 * - Missing feedback is always preserved as unknown, never inferred as failure.
 * - NOTION_TOKEN stays strictly server-side; browser sessions authenticate via HttpOnly cookie
 *   or one-time magic link (?k=<WIDGET_KEY>) which sets the cookie and strips ?k= from the URL.
 */

import { ICON_PNG_BASE64 } from "./icon.js";
import {
  evaluateDayPlanning, evaluateTodayPlanning, renderGateHtml as defaultRenderGateHtml,
  renderHtml as defaultRenderUiHtml, validatePlanningProjection,
} from "./ui.js";

export const NOTION_API_VERSION = "2026-03-11";
export const SNAPSHOT_MARKER = "DAILYTRACK_WIDGET_SNAPSHOT_V1";
const COOKIE_NAME = "dt_key";

function base64ToBytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function parseCookies(header) {
  const map = {};
  if (!header) return map;
  for (const part of header.split(";")) {
    const idx = part.indexOf("=");
    if (idx > 0) {
      const k = part.slice(0, idx).trim();
      const v = part.slice(idx + 1).trim();
      try { map[k] = decodeURIComponent(v); } catch { map[k] = v; }
    }
  }
  return map;
}

function makeSessionCookie(key, isHttps, maxAge = 31536000) {
  const secure = isHttps ? "; Secure" : "";
  return `${COOKIE_NAME}=${encodeURIComponent(key)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${maxAge}${secure}`;
}

function timingSafeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const enc = new TextEncoder();
  const ba = enc.encode(a);
  const bb = enc.encode(b);
  const len = Math.max(ba.length, bb.length);
  let diff = ba.length ^ bb.length;
  for (let i = 0; i < len; i++) {
    diff |= (ba[i] || 0) ^ (bb[i] || 0);
  }
  return diff === 0;
}

function parseRouteMap(raw) {
  if (!raw) return {};
  const trimmed = raw.trim();
  if (trimmed.startsWith("{")) {
    try {
      const obj = JSON.parse(trimmed);
      return obj && typeof obj === "object" ? obj : {};
    } catch {
      return {};
    }
  }
  const map = {};
  for (const part of trimmed.split(",")) {
    const idx = part.indexOf("=");
    if (idx > 0) {
      const k = part.slice(0, idx).trim();
      const v = part.slice(idx + 1).trim();
      if (k && v) map[k] = v;
    }
  }
  return map;
}

async function notionFetch(token, path, method = "GET", body = undefined) {
  const headers = {
    Authorization: `Bearer ${token}`,
    "Notion-Version": NOTION_API_VERSION,
  };
  const init = { method, headers };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const resp = await fetch(`https://api.notion.com/v1/${path}`, init);
  if (!resp.ok) {
    throw new Error(`Notion HTTP ${resp.status}`);
  }
  return resp.json();
}

function richTextPlain(prop) {
  if (!prop) return "";
  const arr = prop.rich_text || prop.title || [];
  return Array.isArray(arr) ? arr.map((x) => x.plain_text || x.text?.content || "").join("") : "";
}

function selectName(prop) {
  return prop?.select?.name ?? null;
}

function localDateKey(isoStr, timeZone) {
  if (!isoStr) return null;
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return null;
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(d);
  const byType = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return `${byType.year}-${byType.month}-${byType.day}`;
}

function recentDates(timeZone, count = 30, now = new Date()) {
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

async function fetchSnapshotFromBlock(token, blockId, statePageId) {
  if (blockId) {
    try {
      const blk = await notionFetch(token, `blocks/${blockId}`);
      const txt = richTextPlain(blk.code || blk.paragraph);
      if (txt) {
        const parsed = JSON.parse(txt);
        if (parsed && parsed.marker === SNAPSHOT_MARKER) return parsed;
      }
    } catch {
      // Fall back to searching statePageId if provided
    }
  }
  if (!statePageId) return null;
  let latest = null;
  const consider = (txt) => {
    if (!txt || !txt.includes(SNAPSHOT_MARKER)) return;
    try {
      const parsed = JSON.parse(txt);
      if (parsed && parsed.marker === SNAPSHOT_MARKER) {
        if (!latest || String(parsed.as_of || "") >= String(latest.as_of || "")) {
          latest = parsed;
        }
      }
    } catch {
      // ignore malformed block
    }
  };
  let cursor = undefined;
  for (let guard = 0; guard < 5; guard++) {
    const q = cursor ? `?page_size=100&start_cursor=${encodeURIComponent(cursor)}` : "?page_size=100";
    const resp = await notionFetch(token, `blocks/${statePageId}/children${q}`);
    for (const blk of resp.results || []) {
      if (blk.in_trash || blk.archived) continue;
      if (blk.type === "code") consider(richTextPlain(blk.code));
      if (blk.type === "toggle" && blk.has_children) {
        const kids = await notionFetch(token, `blocks/${blk.id}/children?page_size=20`);
        for (const child of kids.results || []) {
          if (child.type === "code") consider(richTextPlain(child.code));
        }
      }
    }
    if (!resp.has_more || !resp.next_cursor) break;
    cursor = resp.next_cursor;
  }
  return latest;
}

function safeNotionUrl(raw) {
  return typeof raw === "string" && /^https:\/\/(www\.)?notion\.so\//.test(raw) ? raw : null;
}

async function fetchRecentInbox(token, inboxDataSourceId) {
  if (!inboxDataSourceId) return [];
  const items = [];
  let cursor = undefined;
  for (let guard = 0; guard < 2; guard++) {
    const body = {
      page_size: 100,
      filter: {
        or: [
          { property: "status", select: { equals: "待入库" } },
          { property: "status", select: { equals: "已入库" } },
          { property: "status", select: { equals: "需核对" } },
        ],
      },
      sorts: [{ property: "issued_at", direction: "descending" }],
    };
    if (cursor) body.start_cursor = cursor;
    const resp = await notionFetch(token, `data_sources/${inboxDataSourceId}/query`, "POST", body);
    for (const page of resp.results || []) {
      if (page.in_trash || page.archived) continue;
      const props = page.properties || {};
      items.push({
        title: richTextPlain(props.title),
        url: safeNotionUrl(page.url),
        command_type: selectName(props.command_type),
        status: selectName(props.status) || "待入库",
        route_key: richTextPlain(props.route_key),
        occurred_at: richTextPlain(props.occurred_at) || props.issued_at?.date?.start || null,
        completion_status: selectName(props.completion_status),
        issued_at: props.issued_at?.date?.start || null,
      });
    }
    if (!resp.has_more || !resp.next_cursor) break;
    cursor = resp.next_cursor;
  }
  return items;
}

function readAdviceDate(props) {
  return richTextPlain(props.target_date).trim() || props.target_date?.date?.start?.slice(0, 10) || "";
}

function decodeAdvice(page) {
  const props = page.properties || {};
  const title = richTextPlain(props.title).trim();
  const targetDate = readAdviceDate(props);
  const bullets = richTextPlain(props.bullets).split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const generatedAt = props.generated_at?.date;
  if (!title || !/^\d{4}-\d{2}-\d{2}$/.test(targetDate) ||
      localDateKey(targetDate, "UTC") !== targetDate || bullets.length < 1 || bullets.length > 5 ||
      !generatedAt?.start || generatedAt.end || generatedAt.time_zone ||
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00(?:\.0{1,3})?(?:Z|\+00:00)$/.test(generatedAt.start) ||
      localDateKey(generatedAt.start, "UTC") !== generatedAt.start.slice(0, 10)) return null;
  return { title, target_date: targetDate, bullets, generated_at: generatedAt.start, url: safeNotionUrl(page.url) };
}

async function fetchAdvice(token, adviceDataSourceId, today) {
  if (!adviceDataSourceId) return [];
  try {
    const path = `data_sources/${adviceDataSourceId}/query`;
    const matches = [];
    const seen = new Set();
    let cursor;
    do {
      const response = await notionFetch(token, path, "POST", {
        page_size: 100,
        filter: { property: "target_date", rich_text: { equals: today } },
        ...(cursor ? { start_cursor: cursor } : {}),
      });
      if (!Array.isArray(response.results) || typeof response.has_more !== "boolean" ||
          response.request_status?.type === "incomplete" || (!response.has_more && response.next_cursor)) return [];
      for (const page of response.results) {
        if (page.in_trash || page.is_archived || page.archived) continue;
        if (readAdviceDate(page.properties || {}) !== today) return [];
        matches.push(page);
      }
      cursor = response.has_more ? response.next_cursor : null;
      if (response.has_more && (typeof cursor !== "string" || !cursor || seen.has(cursor))) return [];
      seen.add(cursor);
    } while (cursor);
    const todayCard = matches.length === 1 ? decodeAdvice(matches[0]) : null;
    if (todayCard) return [todayCard];

    const response = await notionFetch(token, path, "POST", {
      page_size: 10,
      sorts: [{ property: "generated_at", direction: "descending" }],
    });
    if (response.request_status?.type === "incomplete") return [];
    return (response.results || []).filter((page) => !page.in_trash && !page.is_archived && !page.archived)
      .map(decodeAdvice).filter((card) => card && card.target_date !== today);
  } catch {
    return [];
  }
}

export function selectBestAdvice(items, today) {
  if (!Array.isArray(items) || !items.length) return null;
  const forToday = items.find((x) => x.target_date === today);
  if (forToday) return { ...forToday, timing: "today" };
  const upcoming = items.find((x) => x.target_date && x.target_date > today);
  if (upcoming) return { ...upcoming, timing: "upcoming" };
  const latest = items[0];
  return { ...latest, timing: latest.target_date && latest.target_date < today ? "past" : "latest" };
}

function statusToCode(status) {
  if (status === "complete") return "c";
  if (status === "partial") return "p";
  if (status === "incomplete") return "i";
  if (status === null) return "n";
  return "u";
}

function combineCellCode(prev, incoming, rollup = false) {
  if (rollup && (prev === "c" || incoming === "c")) return "c";
  if (incoming === "p" || prev === "p") return "p";
  if ((incoming === "c" && prev === "i") || (incoming === "i" && prev === "c")) return "p";
  if (incoming === "c" || prev === "u" || (prev === "n" && incoming === "i")) return incoming;
  return prev;
}

export function scheduleStateFor(schedule, isoDate) {
  if (!schedule || !isoDate) return null;
  const rules = Array.isArray(schedule) ? schedule : [schedule];
  let active = null;
  for (const r of rules) {
    if (!r || typeof r.effective_from !== "string" || !Array.isArray(r.weekdays)) continue;
    if (r.effective_from <= isoDate && (!active || r.effective_from > active.effective_from)) {
      active = r;
    }
  }
  if (!active) return null;
  const parts = String(isoDate).split("-").map(Number);
  if (parts.length !== 3) return null;
  const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  const isoDow = ((dt.getUTCDay() + 6) % 7) + 1;
  return active.weekdays.includes(isoDow) ? "scheduled" : "unscheduled";
}

export function resolveCellCode(mod, isoDate, today = null) {
  const rec = mod?.days?.[isoDate];
  if (rec === "c" || rec === "p" || rec === "i" || rec === "n" || rec === "u") return rec;
  if (mod?.since && isoDate < mod.since) return "pre";
  const sched = scheduleStateFor(mod?.schedule, isoDate);
  if (sched === "unscheduled") return "off";
  if (sched === "scheduled") return "w";
  return isoDate === today ? "b" : "u";
}

function readPlanning(fragment, timeZone) {
  const checked = validatePlanningProjection(fragment);
  if (!checked.valid) return null;
  const p = checked.projection;
  const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  const allowedWarnings = ["conflicting_schedule", "conflicting_evidence", "evidence_unavailable"];
  if (p.timezone !== timeZone || !p.warnings.every((warning) => allowedWarnings.includes(warning)) ||
      (p.warnings.length > 0 && p.focus_status !== "unknown")) return null;
  if (p.focus && (!Number.isSafeInteger(p.plan_revision) || !uuid.test(p.focus.delivery_id) ||
      /[\u0000-\u001f\u007f]/.test(p.focus.label) ||
      p.focus.evidence_ref !== `dailytrack:focus:v1:${p.date}:${p.plan_revision}:${p.focus.delivery_id}`)) return null;
  return p;
}

function planningForWidget(snapshot, timeZone, today, dates, now) {
  const result = {};
  const current = readPlanning(snapshot?.planning, timeZone);
  if (current && evaluateTodayPlanning(current, now).useForToday) result.planning = current;
  const history = {};
  for (const day of dates) {
    if (day === today) {
      if (result.planning) history[day] = result.planning;
      continue;
    }
    const p = readPlanning(snapshot?.planning_days?.[day], timeZone);
    if (p && day <= localDateKey(p.as_of, timeZone) && evaluateDayPlanning(p, day, now)) history[day] = p;
  }
  if (Object.keys(history).length) result.planning_days = history;
  return result;
}

export function mergeLiveData(snapshot, inboxItems, routeMap, now = new Date(), adviceItems = []) {
  const timeZone = snapshot?.timezone || "Asia/Shanghai";
  const dates = recentDates(timeZone, 30, now);
  const dateSet = new Set(dates);
  const today = dates[dates.length - 1];

  const modules = (snapshot?.modules || []).map((m) => ({
    source_id: m.source_id,
    title: m.title,
    depth: Number(m.depth) || 0,
    state: m.state || "active",
    since: m.since || null,
    ...(m.schedule ? { schedule: m.schedule } : {}),
    days: { ...(m.days || {}) },
    pending_days: {},
  }));
  const byTitle = new Map(modules.map((m) => [m.title, m]));

  // Match the imported projection for both root and parent cells.
  const ancestorsOf = new Map();
  const parents = new Set();
  const stack = [];
  modules.forEach((m, idx) => {
    while (stack.length && modules[stack[stack.length - 1]].depth >= m.depth) {
      stack.pop();
    }
    ancestorsOf.set(m, [...stack]);
    if (stack.length) parents.add(modules[stack[stack.length - 1]]);
    stack.push(idx);
  });

  const dailyTotals = {};
  const entriesByDay = {};
  for (const d of dates) {
    const base = snapshot?.daily?.[d] || {};
    dailyTotals[d] = {
      c: Number(base.c) || 0,
      p: Number(base.p) || 0,
      i: Number(base.i) || 0,
      u: Number(base.u) || 0,
      n: Number(base.n) || 0,
      min: base.min ?? null,
      pending: 0,
    };
  }

  let pendingCount = 0;
  let pendingComplete = 0;
  let pendingPartial = 0;
  let pendingIncomplete = 0;
  let pendingUnknown = 0;
  let pendingNA = 0;

  const last7Set = new Set(dates.slice(-7));
  let p7Total = 0;
  let p7C = 0;
  let p7P = 0;
  let p7I = 0;
  let p7U = 0;
  let p7N = 0;

  for (const row of inboxItems || []) {
    if (row.command_type && row.command_type !== "activity.record") continue;
    const dayKey = localDateKey(row.occurred_at, timeZone);
    if (!dayKey || !dateSet.has(dayKey)) continue;
    const isPending = row.status === undefined || row.status === "待入库";
    const needReview = row.status === "需核对";
    const code = statusToCode(row.completion_status);
    const alias = routeMap[row.route_key] || row.route_key || "";

    if (row.title) {
      if (!entriesByDay[dayKey]) entriesByDay[dayKey] = [];
      entriesByDay[dayKey].push({
        title: row.title,
        url: safeNotionUrl(row.url),
        module: alias,
        code,
        pending: isPending,
        need_review: needReview,
      });
    }

    if (!isPending) continue;

    pendingCount += 1;
    if (code === "c") pendingComplete += 1;
    else if (code === "p") pendingPartial += 1;
    else if (code === "i") pendingIncomplete += 1;
    else if (code === "n") pendingNA += 1;
    else pendingUnknown += 1;

    const bucket = dailyTotals[dayKey];
    bucket[code] += 1;
    bucket.pending += 1;

    if (last7Set.has(dayKey)) {
      p7Total += 1;
      if (code === "c") p7C += 1;
      else if (code === "p") p7P += 1;
      else if (code === "i") p7I += 1;
      else if (code === "n") p7N += 1;
      else p7U += 1;
    }

    let mod = byTitle.get(alias);
    if (!mod && alias) {
      mod = { source_id: `route:${row.route_key}`, title: alias, depth: 0, state: "active", since: dayKey, days: {}, pending_days: {} };
      modules.push(mod);
      byTitle.set(alias, mod);
      ancestorsOf.set(mod, []);
    }
    if (mod) {
      if (mod.since && dayKey < mod.since) mod.since = dayKey;
      const prev = mod.days[dayKey] || "u";
      mod.days[dayKey] = combineCellCode(prev, code, mod.depth === 0 || parents.has(mod));
      mod.pending_days[dayKey] = true;
      for (const ancIdx of ancestorsOf.get(mod) || []) {
        const anc = modules[ancIdx];
        if (anc.since && dayKey < anc.since) anc.since = dayKey;
        anc.days[dayKey] = combineCellCode(anc.days[dayKey] || "u", code, true);
        anc.pending_days[dayKey] = true;
      }
    }
  }

  const base30 = snapshot?.summary_30d || { activity: 0, c: 0, p: 0, i: 0, u: 0, n: 0, min: null };
  const base7 = snapshot?.summary_7d || { activity: 0, c: 0, p: 0, i: 0, u: 0, n: 0, min: null };
  const asOfDate = localDateKey(snapshot?.as_of, timeZone);
  const stale = Boolean(asOfDate && asOfDate < today);
  const planningFields = planningForWidget(snapshot, timeZone, today, dates, now);
  const plan = planningFields.planning;
  const visibleAdvice = plan && Array.isArray(adviceItems) ? adviceItems.filter((item) => item.target_date !== today ||
    (plan.day_mode !== "rest" && (!plan.focus || item.title === plan.focus.label))) : adviceItems;

  return {
    ...planningFields,
    timezone: timeZone,
    today,
    as_of: snapshot?.as_of || null,
    stale,
    pending_count: pendingCount,
    dates,
    summary_7d: {
      activity: (base7.activity || 0) + p7Total,
      c: (base7.c || 0) + p7C,
      p: (base7.p || 0) + p7P,
      i: (base7.i || 0) + p7I,
      u: (base7.u || 0) + p7U,
      n: (base7.n || 0) + p7N,
      min: base7.min ?? null,
    },
    summary_30d: {
      activity: (base30.activity || 0) + pendingCount,
      c: (base30.c || 0) + pendingComplete,
      p: (base30.p || 0) + pendingPartial,
      i: (base30.i || 0) + pendingIncomplete,
      u: (base30.u || 0) + pendingUnknown,
      n: (base30.n || 0) + pendingNA,
      min: base30.min ?? null,
    },
    daily: dailyTotals,
    entries: entriesByDay,
    advice: selectBestAdvice(visibleAdvice, today),
    modules,
  };
}

/**
 * Pure, self-contained analytics engine derived strictly from sanitized payload data.
 * Exported for Node unit tests and serialized directly into the client bundle so
 * server tests and browser charts share one identical calculation implementation.
 */
export function computeAnalytics(data, focusSourceId) {
  const dates = Array.isArray(data && data.dates) ? data.dates : [];
  const modules = Array.isArray(data && data.modules) ? data.modules : [];
  const dailyMap = (data && data.daily) || {};
  const today = (data && data.today) || dates[dates.length - 1] || "";
  const firstDate = dates[0] || "";
  const focusMod = focusSourceId ? (modules.find((m) => m.source_id === focusSourceId) || null) : null;

  function isoWeekday(iso) {
    const parts = String(iso).split("-").map(Number);
    if (parts.length !== 3) return 0;
    const d = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
    return (d.getUTCDay() + 6) % 7; // Mon=0 .. Sun=6
  }

  function evalSchedule(schedule, iso) {
    if (!schedule || !iso) return null;
    const rules = Array.isArray(schedule) ? schedule : [schedule];
    let active = null;
    for (let r = 0; r < rules.length; r++) {
      const rule = rules[r];
      if (!rule || typeof rule.effective_from !== "string" || !Array.isArray(rule.weekdays)) continue;
      if (rule.effective_from <= iso && (!active || rule.effective_from > active.effective_from)) active = rule;
    }
    if (!active) return null;
    return active.weekdays.indexOf(isoWeekday(iso) + 1) >= 0 ? "scheduled" : "unscheduled";
  }

  function cellCodeFor(m, d) {
    const daysObj = m.days || {};
    const rec = daysObj[d];
    if (rec === "c" || rec === "p" || rec === "i" || rec === "n" || rec === "u") return rec;
    if (m.since && d < m.since) return "pre";
    const sched = evalSchedule(m.schedule, d);
    if (sched === "unscheduled") return "off";
    if (sched === "scheduled") return "w";
    return "u";
  }

  function calcStreaks(list, isTodaySkipped) {
    let best = 0;
    let run = 0;
    for (let k = 0; k < list.length; k++) {
      if (list[k].preStart) {
        run = 0;
        continue;
      }
      if (list[k].skip) continue;
      if (list[k].active) {
        run += 1;
        if (run > best) best = run;
      } else {
        run = 0;
      }
    }
    let current = 0;
    if (list.length > 0) {
      let idx = list.length - 1;
      if (!list[idx].active) {
        if (isTodaySkipped) return { current: 0, best };
        idx -= 1;
      }
      while (idx >= 0 && !list[idx].preStart && (list[idx].active || list[idx].skip)) {
        if (list[idx].active) current += 1;
        idx -= 1;
      }
    }
    return { current, best };
  }

  const perModule = modules.map((m) => {
    const pendObj = m.pending_days || {};
    const effStart = m.since && m.since > firstDate ? m.since : firstDate;
    let trackedDays = 0;
    let c = 0, p = 0, i = 0, n = 0, w = 0, u = 0, off = 0;
    let c7 = 0, p7 = 0, i7 = 0, n7 = 0;
    const cutoff7 = dates.length >= 7 ? dates[dates.length - 7] : firstDate;

    for (let k = 0; k < dates.length; k++) {
      const d = dates[k];
      const st = cellCodeFor(m, d);
      if (st === "pre") continue;
      if (st === "off") {
        off += 1;
        continue;
      }
      trackedDays += 1;
      if (st === "c") c += 1;
      else if (st === "p") p += 1;
      else if (st === "i") i += 1;
      else if (st === "n") n += 1;
      else if (st === "w") w += 1;
      else u += 1;
      if (d >= cutoff7) {
        if (st === "c") c7 += 1;
        else if (st === "p") p7 += 1;
        else if (st === "i") i7 += 1;
        else if (st === "n") n7 += 1;
      }
    }

    const decided = c + p + i;
    const isNoteOnly = decided === 0 && n > 0;
    const decidedRate = decided > 0 ? Math.round(((c + p * 0.5) / decided) * 100) : null;
    const recordedDays = c + p + i + n;
    const activeDays = isNoteOnly ? n : (c + p);
    const coveragePct = trackedDays > 0 ? Math.round((recordedDays / trackedDays) * 100) : 0;

    const seq = dates.map((d) => {
      const st = cellCodeFor(m, d);
      const preStart = st === "pre";
      const skip = st === "off";
      const active = !preStart && !skip && (st === "c" || st === "p" || (isNoteOnly && st === "n"));
      return { date: d, preStart, skip, active };
    });
    const rawToday = cellCodeFor(m, today);
    const todayCode = rawToday === "pre" ? null : rawToday;
    const streaks = calcStreaks(seq, todayCode === "i");

    return {
      source_id: m.source_id,
      title: m.title,
      depth: Number(m.depth) || 0,
      state: m.state || "active",
      since: m.since || null,
      effStart,
      trackedDays,
      c, p, i, n, w, u, off,
      c7, p7, i7, n7,
      decided,
      decidedRate,
      recordedDays,
      activeDays,
      coveragePct,
      isNoteOnly,
      currentStreak: streaks.current,
      bestStreak: streaks.best,
      todayCode,
      todayPending: Boolean(pendObj[today]),
    };
  });

  let effectiveStart = firstDate;
  if (focusMod) {
    effectiveStart = focusMod.since && focusMod.since > firstDate ? focusMod.since : firstDate;
  } else {
    const sinces = modules.map((m) => m.since).filter(Boolean);
    if (sinces.length === modules.length && sinces.length > 0) {
      const earliest = sinces.reduce((a, b) => (a < b ? a : b));
      if (earliest > firstDate) effectiveStart = earliest;
    }
  }

  const focusMeta = focusMod ? perModule.find((x) => x.source_id === focusMod.source_id) : null;

  const dailySeries = dates.map((d) => {
    if (focusMod) {
      const pendObj = focusMod.pending_days || {};
      const st = cellCodeFor(focusMod, d);
      const preStart = st === "pre";
      const unscheduled = st === "off";
      const awaiting = st === "w";
      const noteOnly = Boolean(focusMeta && focusMeta.isNoteOnly);
      const active = !preStart && !unscheduled && (st === "c" || st === "p" || (noteOnly && st === "n"));
      const score = (preStart || unscheduled) ? 0 : (st === "c" ? 2 : st === "p" ? 1.2 : st === "n" ? 1 : st === "i" ? 0.35 : 0);
      return {
        date: d,
        dow: isoWeekday(d),
        preStart,
        unscheduled,
        awaiting,
        skip: unscheduled,
        c: st === "c" ? 1 : 0,
        p: st === "p" ? 1 : 0,
        i: st === "i" ? 1 : 0,
        n: st === "n" ? 1 : 0,
        w: st === "w" ? 1 : 0,
        u: st === "u" ? 1 : 0,
        min: null,
        pending: pendObj[d] ? 1 : 0,
        active,
        recorded: !preStart && !unscheduled && st !== "u" && st !== "w",
        score,
      };
    }
    const b = dailyMap[d] || { c: 0, p: 0, i: 0, u: 0, n: 0, min: null, pending: 0 };
    const bc = Number(b.c) || 0;
    const bp = Number(b.p) || 0;
    const bi = Number(b.i) || 0;
    const bn = Number(b.n) || 0;
    const bu = Number(b.u) || 0;
    const bmin = b.min === null || b.min === undefined ? null : Number(b.min);
    const total = bc + bp + bi + bn + bu;
    const preStart = Boolean(d < effectiveStart && total === 0 && (!bmin || bmin <= 0));
    const active = !preStart && (bc + bp + bn > 0);
    const recorded = !preStart && (bc + bp + bi + bn > 0 || (bmin !== null && bmin > 0));
    const score = preStart ? 0 : (bc * 2 + bp * 1.2 + bn + (bi > 0 ? 0.5 : 0));
    return {
      date: d,
      dow: isoWeekday(d),
      preStart,
      c: bc, p: bp, i: bi, n: bn, u: bu,
      min: bmin,
      pending: Number(b.pending) || 0,
      active,
      recorded,
      score,
    };
  });

  const lastPoint = dailySeries[dailySeries.length - 1];
  const todaySkippedOnly = Boolean(lastPoint && !lastPoint.active && lastPoint.i > 0);
  const scopeStreaks = calcStreaks(dailySeries, todaySkippedOnly);

  let trackedDays = 0;
  let activeDays = 0;
  let recordedDays = 0;
  let hasDuration = false;
  const weekdayBuckets = Array.from({ length: 7 }, (_, dow) => ({
    dow, days: 0, activeDays: 0, recordedDays: 0, c: 0, p: 0, i: 0, n: 0, scoreSum: 0, minSum: 0,
  }));

  for (let k = 0; k < dailySeries.length; k++) {
    const pt = dailySeries[k];
    if (pt.min !== null && pt.min > 0) hasDuration = true;
    if (pt.preStart || pt.unscheduled) continue;
    trackedDays += 1;
    if (pt.active) activeDays += 1;
    if (pt.recorded) recordedDays += 1;
    const wb = weekdayBuckets[pt.dow];
    wb.days += 1;
    if (pt.active) wb.activeDays += 1;
    if (pt.recorded) wb.recordedDays += 1;
    wb.c += pt.c;
    wb.p += pt.p;
    wb.i += pt.i;
    wb.n += pt.n;
    wb.scoreSum += pt.score;
    if (pt.min !== null && pt.min > 0) wb.minSum += pt.min;
  }

  const weekdays = weekdayBuckets.map((wb) => ({
    ...wb,
    activeRate: wb.days > 0 ? Math.round((wb.activeDays / wb.days) * 100) : 0,
    avgCompleted: wb.days > 0 ? Number(((wb.c + wb.p * 0.5) / wb.days).toFixed(1)) : 0,
    avgScore: wb.days > 0 ? wb.scoreSum / wb.days : 0,
  }));

  let peakWeekday = null;
  let quietWeekday = null;
  const populatedWds = weekdays.filter((w) => w.days > 0);
  if (populatedWds.length > 0 && populatedWds.some((w) => w.scoreSum > 0)) {
    peakWeekday = populatedWds.reduce((best, w) => (w.avgScore > best.avgScore ? w : best), populatedWds[0]);
    quietWeekday = populatedWds.reduce((low, w) => (w.avgScore < low.avgScore ? w : low), populatedWds[0]);
    if (quietWeekday.dow === peakWeekday.dow) quietWeekday = null;
  }

  const s30 = (data && data.summary_30d) || { activity: 0, c: 0, p: 0, i: 0, u: 0, n: 0, min: null };
  const s7 = (data && data.summary_7d) || { activity: 0, c: 0, p: 0, i: 0, u: 0, n: 0, min: null };

  const breakdown = focusMeta
    ? {
        mode: "days",
        total: focusMeta.trackedDays,
        c: focusMeta.c,
        p: focusMeta.p,
        i: focusMeta.i,
        n: focusMeta.n,
        w: focusMeta.w,
        u: focusMeta.u,
        off: focusMeta.off,
        decided: focusMeta.decided,
        decidedRate: focusMeta.decidedRate,
      }
    : (() => {
        const c = Number(s30.c) || 0;
        const p = Number(s30.p) || 0;
        const i = Number(s30.i) || 0;
        const n = Number(s30.n) || 0;
        const u = Number(s30.u) || 0;
        const decided = c + p + i;
        return {
          mode: "records",
          total: c + p + i + n + u,
          c, p, i, n, u,
          decided,
          decidedRate: decided > 0 ? Math.round(((c + p * 0.5) / decided) * 100) : null,
        };
      })();

  const dec7 = focusMeta
    ? (focusMeta.c7 + focusMeta.p7 + focusMeta.i7)
    : ((Number(s7.c) || 0) + (Number(s7.p) || 0) + (Number(s7.i) || 0));
  const rate7 = dec7 > 0
    ? Math.round((((focusMeta ? focusMeta.c7 : (Number(s7.c) || 0)) + (focusMeta ? focusMeta.p7 : (Number(s7.p) || 0)) * 0.5) / dec7) * 100)
    : null;
  const rate30 = breakdown.decidedRate;
  const rateDelta = (rate7 !== null && rate30 !== null) ? (rate7 - rate30) : null;

  const recent7Series = dailySeries.slice(-7).filter((x) => !x.preStart && !x.unscheduled);
  const active7Days = recent7Series.filter((x) => x.active).length;

  return {
    focusMod: focusMeta,
    effectiveStart,
    trackedDays: Math.max(trackedDays, 0),
    activeDays,
    recordedDays,
    coveragePct: trackedDays > 0 ? Math.round((recordedDays / trackedDays) * 100) : 0,
    currentStreak: scopeStreaks.current,
    bestStreak: scopeStreaks.best,
    hasDuration,
    dailySeries,
    weekdays,
    peakWeekday,
    quietWeekday,
    breakdown,
    pace: {
      rate7,
      rate30,
      rateDelta,
      active7Days,
      recent7Window: recent7Series.length,
    },
    perModule,
  };
}

export function buildDemoPayload() {
  const tz = "Asia/Shanghai";
  const dates = recentDates(tz, 30, new Date("2026-11-26T06:04:00Z"));
  const patterns = {
    "职业发展":   "uuccuicccuucicccuiccuccicuccuc",
    "英语交流":   "ucciccuccuuciccuccucuccupcccuu",
    "日常活动":   "cccucciccuccciccpcccpccicccppc",
    "专项训练":   "uiciuciciuiciciuiiciuucicucicu",
    "状态与副线": "ununuunnuununnuunununuununuunu",
  };
  const schedFrom = dates[18];
  const modules = [
    { source_id: "m1", title: "职业发展", depth: 0, state: "active", since: dates[0], schedule: { effective_from: schedFrom, weekdays: [1, 2, 3, 4, 5, 6, 7] }, days: {} },
    { source_id: "m2", title: "英语交流", depth: 0, state: "active", since: dates[0], schedule: { effective_from: schedFrom, weekdays: [1, 2, 3, 4, 5, 6, 7] }, days: {} },
    { source_id: "m3", title: "日常活动", depth: 0, state: "active", since: dates[0], schedule: { effective_from: schedFrom, weekdays: [1, 2, 3, 4, 5, 6, 7] }, days: {} },
    { source_id: "m4", title: "专项训练", depth: 1, state: "active", since: "2026-11-18", schedule: { effective_from: "2026-11-18", weekdays: [1, 3, 5] }, days: {} },
    { source_id: "m5", title: "状态与副线", depth: 0, state: "active", since: dates[0], schedule: { effective_from: schedFrom, weekdays: [] }, days: {} },
  ];
  const daily = {};
  for (const d of dates) daily[d] = { c: 0, p: 0, i: 0, u: 0, n: 0, min: null };
  for (const m of modules) {
    const p = patterns[m.title].padStart(30, "u").slice(-30);
    dates.forEach((d, idx) => {
      if (m.since && d < m.since) return;
      const ch = p[idx];
      if (ch !== "u") {
        m.days[d] = ch;
        daily[d][ch] += 1;
      }
    });
  }
  // Realistic closed session durations on selected days
  daily[dates[18]].min = 40;
  daily[dates[20]].min = 55;
  daily[dates[23]].min = 45;
  daily[dates[24]].min = 60;
  daily[dates[27]].min = 40;
  daily[dates[28]].min = 35;
  daily[dates[29]].min = 50;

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

  const snap = {
    marker: SNAPSHOT_MARKER,
    schema_version: 1,
    timezone: tz,
    as_of: "2026-11-26T06:04:00.000Z",
    summary_7d: { activity: c7 + p7 + i7 + u7 + n7, c: c7, p: p7, i: i7, u: u7, n: n7, min: min7 },
    summary_30d: { activity: c30 + p30 + i30 + u30 + n30, c: c30, p: p30, i: i30, u: u30, n: n30, min: min30 },
    daily,
    modules,
  };
  const recentInbox = [
    {
      title: "英语听力精听 25 分钟 · 完成",
      url: "https://www.notion.so/demo-english-live",
      status: "待入库",
      route_key: "english",
      occurred_at: "2026-11-26T15:30:00+08:00",
      completion_status: "complete",
    },
    {
      title: "DailyTrack 交互看板联调 · 完成",
      url: "https://www.notion.so/demo-career-imported",
      status: "已入库",
      route_key: "career",
      occurred_at: "2026-11-26T14:01:00+08:00",
      completion_status: "complete",
    },
    {
      title: "日常步数达标（未做专项）· 部分",
      url: "https://www.notion.so/demo-daily-partial",
      status: "已入库",
      route_key: "daily",
      occurred_at: "2026-11-25T22:00:00+08:00",
      completion_status: "partial",
    },
    {
      title: "阅读文献并整理方法笔记 · 完成",
      url: "https://www.notion.so/demo-career-24",
      status: "已入库",
      route_key: "career",
      occurred_at: "2026-11-24T22:00:00+08:00",
      completion_status: "complete",
    },
    {
      title: "口语跟读练习 20 分钟 · 完成",
      url: "https://www.notion.so/demo-english-24",
      status: "已入库",
      route_key: "english",
      occurred_at: "2026-11-24T22:00:00+08:00",
      completion_status: "complete",
    },
    {
      title: "晚间散步与精力记录 · 偶发",
      url: "https://www.notion.so/demo-life-23",
      status: "已入库",
      route_key: "life",
      occurred_at: "2026-11-23T21:10:00+08:00",
      completion_status: null,
    },
  ];
  const demoAdvice = [
    {
      title: "优先完成英语听力 20 分钟，并补一次轻度专项训练",
      target_date: "2026-11-26",
      bullets: [
        "英语交流近期连贯性很稳，晚间补 15–20 分钟精听即可延续势头",
        "日常活动连续两天停在「部分」，今天用 10 分钟微专项先把完整度接上",
        "职业发展已完成今日核心推进，其余时间可留白恢复精力",
      ],
      generated_at: "2026-11-26T00:30:00.000Z",
      url: "https://www.notion.so/demo-advice-today",
    },
  ];
  return mergeLiveData(
    snap,
    recentInbox,
    { career: "职业发展", english: "英语交流", daily: "日常活动", training: "专项训练", life: "状态与副线" },
    new Date("2026-11-26T08:00:00Z"),
    demoAdvice
  );
}

export function renderGateHtml(opts) {
  return defaultRenderGateHtml(opts);
}

export function renderHtml(data, opts = {}) {
  const analyticsFnSource = computeAnalytics.toString().replace(/<\//g, "<\\/");
  return defaultRenderUiHtml(data, { ...opts, analyticsFnSource });
}

export async function handleRequest(request, env, uiOverride = null) {
  const gateHtml = uiOverride?.renderGateHtml || defaultRenderGateHtml;
  const appHtml = (data, opts = {}) => (uiOverride?.renderHtml || defaultRenderUiHtml)(data, { ...opts, analyticsFnSource: computeAnalytics.toString().replace(/<\//g, "<\\/") });
  const url = new URL(request.url);
  const path = url.pathname;
  const isHttps = url.protocol === "https:";
  const headers = {
    "Cache-Control": "private, no-store, max-age=0",
    "X-Robots-Tag": "noindex, nofollow",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'self'",
  };

  // Public static PWA shell assets (zero personal data)
  if (path === "/icon.png") {
    return new Response(base64ToBytes(ICON_PNG_BASE64), {
      status: 200,
      headers: {
        "Content-Type": "image/png",
        "Cache-Control": "public, max-age=86400",
        "X-Robots-Tag": "noindex, nofollow",
      },
    });
  }
  if (path === "/manifest.webmanifest") {
    const manifest = {
      name: "DailyTrack",
      short_name: "DailyTrack",
      start_url: "/",
      scope: "/",
      display: "standalone",
      background_color: "#F5F1E9",
      theme_color: "#1F4D3B",
      icons: [
        { src: "/icon.png", sizes: "512x512", type: "image/png", purpose: "any maskable" },
      ],
    };
    return new Response(JSON.stringify(manifest), {
      status: 200,
      headers: {
        "Content-Type": "application/manifest+json; charset=utf-8",
        "Cache-Control": "public, max-age=3600",
        "X-Robots-Tag": "noindex, nofollow",
      },
    });
  }
  if (path === "/sw.js") {
    const sw = [
      'const STATIC_CACHE = "dailytrack-static-v1";',
      'self.addEventListener("install", () => self.skipWaiting());',
      'self.addEventListener("activate", (e) => {',
      '  e.waitUntil((async () => {',
      '    const keys = await caches.keys();',
      '    await Promise.all(keys.filter((k) => k !== STATIC_CACHE).map((k) => caches.delete(k)));',
      '    await self.clients.claim();',
      '  })());',
      '});',
      'self.addEventListener("fetch", (e) => {',
      '  const req = e.request;',
      '  if (req.method !== "GET") return;',
      '  const u = new URL(req.url);',
      '  if (u.origin !== self.location.origin) return;',
      '  if (!u.pathname.startsWith("/fonts/") && u.pathname !== "/icon.png") return;',
      '  e.respondWith((async () => {',
      '    const cache = await caches.open(STATIC_CACHE);',
      '    const cached = await cache.match(req);',
      '    if (cached) return cached;',
      '    const resp = await fetch(req);',
      '    if (resp && resp.ok) cache.put(req, resp.clone());',
      '    return resp;',
      '  })());',
      '});',
    ].join("\n");
    return new Response(sw, {
      status: 200,
      headers: {
        "Content-Type": "application/javascript; charset=utf-8",
        "Cache-Control": "no-cache",
        "X-Robots-Tag": "noindex, nofollow",
      },
    });
  }

  if (env.DEMO_MODE === "1" || env.DEMO_MODE === "true") {
    const data = buildDemoPayload();
    if (url.searchParams.get("format") === "json") {
      return new Response(JSON.stringify(data), {
        status: 200,
        headers: { ...headers, "Content-Type": "application/json; charset=utf-8" },
      });
    }
    return new Response(appHtml(data, {
      lang: url.searchParams.get("lang") || "auto",
      theme: url.searchParams.get("theme") || "auto",
      canLogout: false,
    }), {
      status: 200,
      headers: { ...headers, "Content-Type": "text/html; charset=utf-8" },
    });
  }

  const requiredKey = env.WIDGET_KEY;
  if (!requiredKey) {
    return new Response("Misconfigured", { status: 500, headers: { ...headers, "Content-Type": "text/plain; charset=utf-8" } });
  }

  // Session lock / logout
  if (path === "/logout" && request.method === "POST") {
    return new Response(null, {
      status: 303,
      headers: {
        ...headers,
        Location: "/",
        "Set-Cookie": makeSessionCookie("", isHttps, 0),
      },
    });
  }

  // Password gate submit
  if (path === "/auth" && request.method === "POST") {
    const rawBody = await request.text();
    const form = new URLSearchParams(rawBody);
    const submitted = form.get("k") || "";
    if (!timingSafeEqual(submitted, requiredKey)) {
      return new Response(gateHtml({ invalid: true }), {
        status: 401,
        headers: { ...headers, "Content-Type": "text/html; charset=utf-8" },
      });
    }
    return new Response(null, {
      status: 303,
      headers: {
        ...headers,
        Location: "/",
        "Set-Cookie": makeSessionCookie(requiredKey, isHttps),
      },
    });
  }

  const queryKey = url.searchParams.get("k");
  const cookies = parseCookies(request.headers.get("cookie"));
  const cookieKey = cookies[COOKIE_NAME] || "";
  const queryValid = Boolean(queryKey && timingSafeEqual(queryKey, requiredKey));
  const cookieValid = Boolean(cookieKey && timingSafeEqual(cookieKey, requiredKey));

  // Explicit wrong ?k= or unauthenticated JSON API request -> strict 403
  if ((queryKey !== null && !queryValid) || (url.searchParams.get("format") === "json" && !queryValid && !cookieValid)) {
    return new Response("Forbidden", { status: 403, headers: { ...headers, "Content-Type": "text/plain; charset=utf-8" } });
  }

  // Magic link (?k=<valid>) for browser HTML: set HttpOnly cookie and redirect to clean "/" URL
  if (queryValid && url.searchParams.get("format") !== "json" && url.searchParams.get("embed") !== "1") {
    const clean = new URL(url.origin + "/");
    for (const keep of ["lang", "theme", "view"]) {
      const v = url.searchParams.get(keep);
      if (v) clean.searchParams.set(keep, v);
    }
    return new Response(null, {
      status: 302,
      headers: {
        ...headers,
        Location: clean.pathname + clean.search,
        "Set-Cookie": makeSessionCookie(requiredKey, isHttps),
      },
    });
  }

  // Bare browser visit without cookie -> serene unlock gate (401)
  if (!queryValid && !cookieValid) {
    return new Response(gateHtml({ invalid: false }), {
      status: 401,
      headers: { ...headers, "Content-Type": "text/html; charset=utf-8" },
    });
  }

  if (!env.NOTION_TOKEN) {
    return new Response("Misconfigured", { status: 500, headers: { ...headers, "Content-Type": "text/plain; charset=utf-8" } });
  }

  try {
    const now = new Date();
    const [snapshot, recentInbox] = await Promise.all([
      fetchSnapshotFromBlock(env.NOTION_TOKEN, env.WIDGET_SNAPSHOT_BLOCK_ID, env.WIDGET_STATE_PAGE_ID),
      fetchRecentInbox(env.NOTION_TOKEN, env.INBOX_DATA_SOURCE_ID),
    ]);
    const today = localDateKey(now.toISOString(), snapshot?.timezone || "Asia/Shanghai");
    const adviceItems = await fetchAdvice(env.NOTION_TOKEN, env.ADVICE_DATA_SOURCE_ID, today);
    const snapshotRoutes = snapshot?.route_map && typeof snapshot.route_map === "object" ? snapshot.route_map : {};
    const routeMap = { ...parseRouteMap(env.ROUTE_MAP || ""), ...snapshotRoutes };
    const payload = mergeLiveData(snapshot, recentInbox, routeMap, now, adviceItems);
    if (url.searchParams.get("format") === "json") {
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { ...headers, "Content-Type": "application/json; charset=utf-8" },
      });
    }
    return new Response(appHtml(payload, {
      lang: url.searchParams.get("lang") || "auto",
      theme: url.searchParams.get("theme") || "auto",
      canLogout: cookieValid,
    }), {
      status: 200,
      headers: { ...headers, "Content-Type": "text/html; charset=utf-8" },
    });
  } catch {
    return new Response("Upstream Notion error", {
      status: 502,
      headers: { ...headers, "Content-Type": "text/plain; charset=utf-8" },
    });
  }
}
