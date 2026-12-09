import assert from "node:assert/strict";
import test from "node:test";
import { buildDemoPayload, computeAnalytics, handleRequest, mergeLiveData, renderHtml, resolveCellCode, scheduleStateFor, selectBestAdvice, SNAPSHOT_MARKER } from "./core.js";

test("enforces auth gate, magic-link HttpOnly cookie redirect, and strict 403 on wrong key or API", async () => {
  const env = { WIDGET_KEY: "top-secret-key", NOTION_TOKEN: "unused" };
  // Bare browser GET / shows unlock gate with 401 + privacy headers
  const bare = await handleRequest(new Request("https://app.example.test/"), env);
  assert.equal(bare.status, 401);
  assert.equal(bare.headers.get("Cache-Control"), "private, no-store, max-age=0");
  assert.equal(bare.headers.get("X-Robots-Tag"), "noindex, nofollow");
  const csp = bare.headers.get("Content-Security-Policy") || "";
  assert.match(csp, /style-src 'self' 'unsafe-inline'/);
  assert.match(csp, /font-src 'self'/);
  const gateBody = await bare.text();
  assert.match(gateBody, /action="\/auth"/);
  assert.match(gateBody, /href="\/fonts\/latin\.css"/);

  // Unauthenticated JSON API and wrong ?k= return strict 403
  const apiNoKey = await handleRequest(new Request("https://app.example.test/?format=json"), env);
  assert.equal(apiNoKey.status, 403);
  const wrongKey = await handleRequest(new Request("https://app.example.test/?k=wrong-key"), env);
  assert.equal(wrongKey.status, 403);

  // Valid magic link ?k= sets HttpOnly Secure cookie and redirects to clean /
  const magic = await handleRequest(new Request("https://app.example.test/?k=top-secret-key&theme=dark"), env);
  assert.equal(magic.status, 302);
  assert.equal(magic.headers.get("Location"), "/?theme=dark");
  const cookie = magic.headers.get("Set-Cookie") || "";
  assert.match(cookie, /dt_key=top-secret-key/);
  assert.match(cookie, /HttpOnly/);
  assert.match(cookie, /Secure/);

  // POST /auth rejects wrong key with 401 and accepts valid key with 303 + cookie
  const badAuth = await handleRequest(new Request("https://app.example.test/auth", {
    method: "POST", body: "k=nope", headers: { "Content-Type": "application/x-www-form-urlencoded" },
  }), env);
  assert.equal(badAuth.status, 401);
  const okAuth = await handleRequest(new Request("https://app.example.test/auth", {
    method: "POST", body: "k=top-secret-key", headers: { "Content-Type": "application/x-www-form-urlencoded" },
  }), env);
  assert.equal(okAuth.status, 303);
  assert.match(okAuth.headers.get("Set-Cookie") || "", /dt_key=top-secret-key/);

  // Static PWA endpoints serve cleanly without requiring key
  const manifest = await handleRequest(new Request("https://app.example.test/manifest.webmanifest"), env);
  assert.equal(manifest.status, 200);
  assert.equal((await manifest.json()).display, "standalone");
  const icon = await handleRequest(new Request("https://app.example.test/icon.png"), env);
  assert.equal(icon.status, 200);
  assert.equal(icon.headers.get("Content-Type"), "image/png");
  const sw = await handleRequest(new Request("https://app.example.test/sw.js"), env);
  assert.equal(sw.status, 200);
  const swText = await sw.text();
  assert.match(swText, /\/fonts\//);
  assert.match(swText, /dailytrack-static-v1/);
  assert.ok(!swText.includes('caches.add("/")'));
});

test("demo mode serves sanitized JSON and self-contained HTML", async () => {
  const env = { DEMO_MODE: "1" };
  const jsonResp = await handleRequest(new Request("https://widget.example.test/?format=json"), env);
  assert.equal(jsonResp.status, 200);
  const data = await jsonResp.json();
  assert.equal(data.dates.length, 30);
  assert.equal(data.modules.length, 5);
  assert.equal(data.pending_count, 1);

  const htmlResp = await handleRequest(new Request("https://widget.example.test/?lang=en&theme=dark"), env);
  assert.equal(htmlResp.status, 200);
  const html = await htmlResp.text();
  assert.match(html, /data-theme="dark"/);
  assert.match(html, /lang="en"/);
  assert.match(html, /<script id="dt-data" type="application\/json">/);

  // Verify 4-locale rendering (zh-CN, zh-TW, en, ja), per-locale CJK CSS links, and backward-compatible ?lang=zh
  for (const [qp, expectedLang, expectedOpt, expectedCjkCss] of [
    ["zh", "zh-CN", "简体中文", "/fonts/zh-cn.css"],
    ["zh-CN", "zh-CN", "简体中文", "/fonts/zh-cn.css"],
    ["zh-TW", "zh-TW", "繁體中文", "/fonts/zh-tw.css"],
    ["ja", "ja", "日本語", "/fonts/ja.css"],
    ["en", "en", "English", null],
  ]) {
    const r = await handleRequest(new Request(`https://widget.example.test/?lang=${qp}`), env);
    assert.equal(r.status, 200);
    const body = await r.text();
    assert.match(body, new RegExp(`<html lang="${expectedLang}"`));
    assert.ok(body.includes(expectedOpt));
    assert.match(body, new RegExp(`:root:lang\\(${expectedLang}\\)`));
    assert.ok(body.includes('href="/fonts/latin.css"'));
    if (expectedCjkCss) {
      assert.ok(body.includes(`id="dt-cjk-font" rel="stylesheet" href="${expectedCjkCss}"`));
    } else {
      assert.ok(!body.includes('id="dt-cjk-font"'));
    }
  }
});

test("mergeLiveData overlays staged Inbox rows accurately, rolls up partial, and avoids double-counting imported rows", () => {
  const snap = {
    marker: SNAPSHOT_MARKER,
    schema_version: 1,
    timezone: "Asia/Shanghai",
    as_of: "2026-11-25T10:00:00.000Z",
    summary_7d: { activity: 2, c: 1, p: 0, i: 1, u: 0, n: 0, min: 30 },
    summary_30d: { activity: 10, c: 6, p: 0, i: 3, u: 1, n: 0, min: 120 },
    daily: { "2026-11-25": { c: 1, p: 0, i: 0, u: 0, n: 0, min: 30 } },
    modules: [
      { source_id: "m1", title: "职业发展", depth: 0, state: "active", days: { "2026-11-25": "c" } },
      { source_id: "m2", title: "英语交流", depth: 0, state: "active", days: { "2026-11-26": "i" } },
      { source_id: "m3", title: "日常活动", depth: 0, state: "active", since: "2026-11-26", days: { "2026-11-26": "c" } },
      { source_id: "m4", title: "专项训练", depth: 1, state: "active", since: "2026-11-26", days: {} },
    ],
  };
  const inbox = [
    // Pending complete on a day where english already had incomplete -> root becomes complete ('c')
    { title: "英语练习", url: "https://www.notion.so/abc", status: "待入库", route_key: "english",
      occurred_at: "2026-11-26T14:00:00+08:00", completion_status: "complete" },
    // Pending incomplete on child module -> parent 日常活动 retains 'c'
    { title: "专项未做", url: "javascript:alert(1)", status: "待入库", route_key: "training",
      occurred_at: "2026-11-26T15:00:00+08:00", completion_status: "incomplete" },
    // Already imported row -> listed in entries for drawer/log, NOT double-counted into pending/totals
    { title: "已入库记录", url: "https://notion.so/xyz", status: "已入库", route_key: "career",
      occurred_at: "2026-11-25T16:00:00+08:00", completion_status: "partial" },
    // Error review row -> surfaced in entries with need_review=true, never counted into pending/totals
    { title: "格式待查", url: "https://notion.so/err", status: "需核对", route_key: "career",
      occurred_at: "2026-11-25T17:00:00+08:00", completion_status: "complete" },
    // Promotion rows (both pending and imported) must never enter activity totals or the activity log
    { title: "每日散步", url: "https://notion.so/promote1", command_type: "module.promote", status: "待入库",
      route_key: "walking", occurred_at: null, issued_at: "2026-11-26T16:00:00Z", completion_status: null },
    { title: "个人项目", url: "https://notion.so/promote2", command_type: "module.promote", status: "已入库",
      route_key: "personal_projects", occurred_at: "2026-11-26T16:05:00Z", completion_status: null },
    // Out of 30d window should be ignored
    { title: "旧记录", status: "待入库", route_key: "career",
      occurred_at: "2026-09-01T10:00:00+08:00", completion_status: "complete" },
  ];
  const merged = mergeLiveData(
    snap,
    inbox,
    { career: "职业发展", english: "英语交流", daily: "日常活动", training: "专项训练" },
    new Date("2026-11-26T09:00:00Z")
  );
  assert.equal(merged.stale, true);
  assert.equal(merged.pending_count, 2);
  assert.equal(merged.summary_7d.activity, 4);
  assert.equal(merged.summary_7d.c, 2);
  assert.equal(merged.summary_7d.i, 2);
  assert.equal(merged.summary_30d.activity, 12);
  // Root day is complete when at least one activity is complete
  const eng = merged.modules.find((m) => m.title === "英语交流");
  assert.equal(eng.days["2026-11-26"], "c");
  assert.equal(eng.pending_days["2026-11-26"], true);
  // Parent stays complete; the child keeps its actual incomplete state
  const dailyMod = merged.modules.find((m) => m.title === "日常活动");
  assert.equal(dailyMod.days["2026-11-26"], "c");
  assert.equal(merged.modules.find((m) => m.title === "专项训练").days["2026-11-26"], "i");
  assert.equal(dailyMod.since, "2026-11-26");
  // Backfilled pending item before a module's since pulls since earlier
  const backfilled = mergeLiveData(
    snap,
    [{ title: "历史补录", status: "待入库", route_key: "training", occurred_at: "2026-11-20T22:00:00+08:00", completion_status: "complete" }],
    { daily: "日常活动", training: "专项训练" },
    new Date("2026-11-26T09:00:00Z")
  );
  assert.equal(backfilled.modules.find((m) => m.title === "专项训练").since, "2026-11-20");
  assert.equal(backfilled.modules.find((m) => m.title === "日常活动").since, "2026-11-20");
  // Entries preserve valid Notion URLs and strip unsafe URLs
  assert.equal(merged.entries["2026-11-26"].length, 2);
  assert.equal(merged.entries["2026-11-26"][0].url, "https://www.notion.so/abc");
  assert.equal(merged.entries["2026-11-26"][1].url, null);
  assert.equal(merged.entries["2026-11-25"].length, 2);
  assert.equal(merged.entries["2026-11-25"][0].pending, false);
  assert.equal(merged.entries["2026-11-25"][1].need_review, true);
});

test("mixed career activities keep the root complete regardless of pending order", () => {
  const day = "2026-11-30";
  const snapshot = {
    timezone: "Asia/Shanghai",
    modules: [{ source_id: "m1", title: "Career", depth: 0, days: {} },
      { source_id: "m2", title: "Project", depth: 1, days: {} }],
  };
  const rows = [
    { title: "Complete", route_key: "project", completion_status: "complete" },
    { title: "Partial", route_key: "project", completion_status: "partial" },
    { title: "Complete", route_key: "career", completion_status: "complete" },
  ].map((row) => ({ ...row, occurred_at: day + "T14:00:00+08:00" }));
  for (const ordered of [rows, [...rows].reverse()]) {
    const result = mergeLiveData(snapshot, ordered, { career: "Career", project: "Project" },
      new Date(day + "T12:00:00Z"));
    assert.equal(result.modules[0].days[day], "c");
    assert.equal(result.modules[1].days[day], "p");
    assert.deepEqual(result.entries[day].map((entry) => entry.code).sort(), ["c", "c", "p"]);
    assert.equal(result.summary_7d.c, 2);
    assert.equal(result.summary_7d.p, 1);
  }
});

test("renderHtml escapes script-breaking characters in JSON payload and emits valid inline JS", () => {
  const demo = buildDemoPayload();
  demo.modules[0].title = "</script><img src=x>";
  const html = renderHtml(demo);
  assert.ok(!html.includes("</script><img"));
  assert.ok(html.includes("\\u003c/script>"));
  const m = html.match(/<script>([\s\S]*?)<\/script>/);
  assert.ok(m, "inline client script must exist");
  assert.ok(m[1].includes("durNode("), "structured duration formatter must be emitted");
  assert.ok(m[1].includes("const __name ="), "esbuild keepNames __name helper must be defined for bundled Workers");
  assert.ok(m[1].includes("完成率") && m[1].includes("记录率") && m[1].includes("完成节奏") && m[1].includes("百分点") && m[1].includes("连续/最佳"));
  assert.ok(!m[1].includes("判定率") && !m[1].includes("覆盖率"));
  // Parsing via Function constructor catches any syntax errors in embedded JS
  assert.doesNotThrow(() => new Function(m[1]));
  // Verify __name helper works when esbuild keepNames wraps serialized functions
  const helperMatch = m[1].match(/const __name = [^\n]+;/);
  assert.ok(helperMatch);
  const probeFn = new Function(`${helperMatch[0]} return __name(function f() {}, "f").name;`);
  assert.equal(probeFn(), "f");
});

test("selectBestAdvice prioritizes today, then upcoming, then latest past", () => {
  const items = [
    { title: "明日建议", target_date: "2026-11-27", bullets: ["a"] },
    { title: "今日建议", target_date: "2026-11-26", bullets: ["b"] },
    { title: "昨日建议", target_date: "2026-11-25", bullets: ["c"] },
  ];
  assert.equal(selectBestAdvice(items, "2026-11-26").timing, "today");
  assert.equal(selectBestAdvice(items, "2026-11-26").title, "今日建议");
  assert.equal(selectBestAdvice([items[0], items[2]], "2026-11-26").timing, "upcoming");
  assert.equal(selectBestAdvice([items[2]], "2026-11-26").timing, "past");
  assert.equal(selectBestAdvice([], "2026-11-26"), null);
});

function advicePage(title, day, bullets = "30 分钟英语") {
  return {
    properties: {
      title: { title: [{ plain_text: title }] },
      target_date: { rich_text: [{ plain_text: day }] },
      bullets: { rich_text: [{ plain_text: bullets }] },
      generated_at: { date: { start: "2026-11-25T16:00:00.000+00:00" } },
    },
  };
}

test("Advice queries and displays the reporting timezone's exact day through the last page", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: Date.parse("2026-11-25T16:01:00Z") });
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    if (url.endsWith("/blocks/snapshot")) {
      return Response.json({ type: "code", code: { rich_text: [{ plain_text: JSON.stringify({
        marker: SNAPSHOT_MARKER, schema_version: 1, timezone: "Asia/Shanghai", modules: [],
        as_of: "2026-11-25T15:59:00Z",
      }) }] } });
    }
    const body = JSON.parse(options.body);
    calls.push(body);
    return body.start_cursor
      ? Response.json({ results: [advicePage("今日重点", "2026-11-26")], has_more: false, next_cursor: null })
      : Response.json({ results: [], has_more: true, next_cursor: "second-page" });
  });
  const resp = await handleRequest(new Request("https://app.example.test/?format=json", {
    headers: { Cookie: "dt_key=synthetic-key" },
  }), {
    WIDGET_KEY: "synthetic-key", NOTION_TOKEN: "synthetic-token", WIDGET_SNAPSHOT_BLOCK_ID: "snapshot",
    ADVICE_DATA_SOURCE_ID: "synthetic-advice",
  });
  assert.equal(resp.status, 200);
  const { advice } = await resp.json();
  assert.equal(advice.timing, "today");
  assert.deepEqual(advice.bullets, ["30 分钟英语"]);
  assert.equal(calls.length, 2);
  assert.deepEqual(calls[0].filter, { property: "target_date", rich_text: { equals: "2026-11-26" } });
  assert.equal(calls[1].start_cursor, "second-page");
  assert.deepEqual(calls[1].filter, calls[0].filter);
});

test("Advice fallback never relabels a conflicting or incomplete today card", async (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: Date.parse("2026-11-25T16:01:00Z") });
  const today = advicePage("今日", "2026-11-26");
  const tomorrow = advicePage("明日", "2026-11-27");
  let mode = "duplicate";
  let fallbackCalls = 0;
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.match(url, /synthetic-advice\/query$/);
    const body = JSON.parse(options.body);
    if (!body.filter) {
      fallbackCalls++;
      return Response.json({ results: [today, tomorrow], has_more: false });
    }
    if (mode === "denied") return new Response(null, { status: 403 });
    if (mode === "incomplete") return Response.json({ results: [today], has_more: true, next_cursor: null });
    if (mode === "missing") return Response.json({ results: [], has_more: false });
    return body.start_cursor
      ? Response.json({ results: [advicePage("冲突", "2026-11-26", "")], has_more: false })
      : Response.json({ results: [today], has_more: true, next_cursor: "second-page" });
  });
  const env = { WIDGET_KEY: "synthetic-key", NOTION_TOKEN: "synthetic-token", ADVICE_DATA_SOURCE_ID: "synthetic-advice" };
  for (const scenario of ["duplicate", "missing", "incomplete", "denied"]) {
    mode = scenario;
    const resp = await handleRequest(new Request("https://app.example.test/?format=json", {
      headers: { Cookie: "dt_key=synthetic-key" },
    }), env);
    assert.equal(resp.status, 200);
    const { advice } = await resp.json();
    if (scenario === "duplicate" || scenario === "missing") {
      assert.equal(advice.title, "明日");
      assert.equal(advice.timing, "upcoming");
    } else {
      assert.equal(advice, null);
    }
  }
  assert.equal(fallbackCalls, 2);
});

test("computeAnalytics respects since, unknown!=incomplete, streaks, weekday ISO mapping, and module focus", () => {
  const dates = [
    "2026-11-20", // Fri (4)
    "2026-11-21", // Sat (5)
    "2026-11-22", // Sun (6)
    "2026-11-23", // Mon (0)
    "2026-11-24", // Tue (1)
    "2026-11-25", // Wed (2)
    "2026-11-26", // Thu (3) -> today
  ];
  const payload = {
    today: "2026-11-26",
    dates,
    summary_7d: { activity: 7, c: 4, p: 1, i: 1, u: 0, n: 1, min: 45 },
    summary_30d: { activity: 7, c: 4, p: 1, i: 1, u: 0, n: 1, min: 45 },
    daily: {
      "2026-11-20": { c: 0, p: 0, i: 0, u: 0, n: 0, min: null, pending: 0 },
      "2026-11-21": { c: 0, p: 0, i: 0, u: 0, n: 0, min: null, pending: 0 },
      "2026-11-22": { c: 1, p: 0, i: 0, u: 0, n: 0, min: null, pending: 0 },
      "2026-11-23": { c: 1, p: 0, i: 0, u: 0, n: 1, min: 45, pending: 0 },
      "2026-11-24": { c: 1, p: 1, i: 0, u: 0, n: 0, min: null, pending: 0 },
      "2026-11-25": { c: 1, p: 0, i: 1, u: 0, n: 0, min: null, pending: 0 },
      "2026-11-26": { c: 0, p: 0, i: 0, u: 0, n: 0, min: null, pending: 0 }, // unknown today -> should NOT break streak!
    },
    modules: [
      {
        source_id: "m1", title: "英语", depth: 0, state: "active", since: "2026-11-22",
        days: { "2026-11-22": "c", "2026-11-23": "c", "2026-11-24": "p", "2026-11-25": "c" },
        pending_days: {},
      },
      {
        source_id: "m2", title: "专项", depth: 1, state: "active", since: "2026-11-24",
        days: { "2026-11-24": "c", "2026-11-25": "i", "2026-11-26": "i" },
        pending_days: {},
      },
      {
        source_id: "m3", title: "副线", depth: 0, state: "active", since: "2026-11-22",
        days: { "2026-11-23": "n" },
        pending_days: {},
      },
    ],
  };

  const agg = computeAnalytics(payload, null);
  assert.equal(agg.effectiveStart, "2026-11-22");
  assert.equal(agg.trackedDays, 5);
  assert.equal(agg.activeDays, 4);
  assert.equal(agg.currentStreak, 4); // 11-22..11-25 preserved when 11-26 is unknown
  assert.equal(agg.bestStreak, 4);
  assert.equal(agg.hasDuration, true);
  assert.equal(agg.breakdown.decidedRate, 75); // (4 + 0.5) / 6 = 75%

  // Per-module honesty checks
  const m1 = agg.perModule.find((m) => m.source_id === "m1");
  assert.equal(m1.trackedDays, 5);
  assert.equal(m1.currentStreak, 4);
  assert.equal(m1.decidedRate, 88); // (3 + 0.5) / 4 = 87.5 -> 88%
  const m2 = agg.perModule.find((m) => m.source_id === "m2");
  assert.equal(m2.trackedDays, 3); // since 2026-11-24
  assert.equal(m2.currentStreak, 0); // explicitly skipped today
  assert.equal(m2.bestStreak, 1);
  assert.equal(m2.decidedRate, 33);
  const m3 = agg.perModule.find((m) => m.source_id === "m3");
  assert.equal(m3.isNoteOnly, true);
  assert.equal(m3.decidedRate, null);
  assert.equal(m3.bestStreak, 1);

  // Module-focused analytics
  const focused = computeAnalytics(payload, "m2");
  assert.equal(focused.trackedDays, 3);
  assert.equal(focused.dailySeries.filter((x) => x.preStart).length, 4);
  assert.equal(focused.breakdown.mode, "days");
  assert.equal(focused.breakdown.c, 1);
  assert.equal(focused.breakdown.i, 2);
  assert.equal(focused.weekdays[1].activeRate, 100); // Tue 2026-11-24 active
  assert.equal(focused.weekdays[2].activeRate, 0);   // Wed 2026-11-25 skipped
});

test("POST /logout clears session cookie and redirects to gate", async () => {
  const env = { WIDGET_KEY: "top-secret-key", NOTION_TOKEN: "unused" };
  const resp = await handleRequest(new Request("https://app.example.test/logout", { method: "POST" }), env);
  assert.equal(resp.status, 303);
  assert.equal(resp.headers.get("Location"), "/");
  assert.match(resp.headers.get("Set-Cookie") || "", /Max-Age=0/);
});

test("handleRequest merges snapshot.route_map over env.ROUTE_MAP and skips module.promote rows", async () => {
  const snap = {
    marker: SNAPSHOT_MARKER,
    schema_version: 1,
    timezone: "Asia/Shanghai",
    as_of: new Date().toISOString(),
    summary_7d: { activity: 1, c: 1, p: 0, i: 0, u: 0, n: 0, min: null },
    summary_30d: { activity: 1, c: 1, p: 0, i: 0, u: 0, n: 0, min: null },
    daily: {},
    route_map: { career: "职业发展（新版）", walking: "每日散步" },
    modules: [
      { source_id: "m1", title: "职业发展（新版）", depth: 0, state: "active", route_key: "career", days: {} },
      { source_id: "m2", title: "每日散步", depth: 0, state: "active", route_key: "walking", days: {} },
    ],
  };
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai" }).format(new Date());
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url) => {
    const target = String(url);
    if (target.endsWith("/blocks/blk-snap")) {
      return new Response(JSON.stringify({
        type: "code",
        code: { rich_text: [{ plain_text: JSON.stringify(snap) }] },
      }), { status: 200 });
    }
    if (target.endsWith("/data_sources/ds-inbox/query")) {
      return new Response(JSON.stringify({
        results: [
          {
            url: "https://www.notion.so/promote-row",
            properties: {
              title: { title: [{ plain_text: "每日散步" }] },
              command_type: { select: { name: "module.promote" } },
              status: { select: { name: "待入库" } },
              route_key: { rich_text: [{ plain_text: "walking" }] },
              issued_at: { date: { start: `${today}T10:00:00.000Z` } },
            },
          },
          {
            url: "https://www.notion.so/walk-row",
            properties: {
              title: { title: [{ plain_text: "散步 8000 步" }] },
              command_type: { select: { name: "activity.record" } },
              status: { select: { name: "待入库" } },
              route_key: { rich_text: [{ plain_text: "walking" }] },
              occurred_at: { rich_text: [{ plain_text: `${today}T20:00:00+08:00` }] },
              completion_status: { select: { name: "complete" } },
              issued_at: { date: { start: `${today}T12:00:00.000Z` } },
            },
          },
        ],
        has_more: false,
      }), { status: 200 });
    }
    return new Response(JSON.stringify({ results: [], has_more: false }), { status: 200 });
  };
  try {
    const resp = await handleRequest(new Request("https://app.example.test/?format=json", {
      headers: { Cookie: "dt_key=top-secret-key" },
    }), {
      WIDGET_KEY: "top-secret-key",
      NOTION_TOKEN: "secret-notion",
      WIDGET_SNAPSHOT_BLOCK_ID: "blk-snap",
      INBOX_DATA_SOURCE_ID: "ds-inbox",
      ROUTE_MAP: "career=旧职业发展",
    });
    assert.equal(resp.status, 200);
    const data = await resp.json();
    assert.equal(data.pending_count, 1);
    assert.equal(data.entries[today].length, 1);
    assert.equal(data.entries[today][0].module, "每日散步");
    const walkMod = data.modules.find((m) => m.title === "每日散步");
    assert.equal(walkMod.days[today], "c");
    assert.equal(walkMod.pending_days[today], true);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("matrix schedule distinguishes unscheduled, awaiting feedback, historical unknown, and real outcome precedence without changing completion denominator", () => {
  // 2026-11-23 Mon (1) .. 2026-11-29 Sun (7)
  const dates = [
    "2026-11-23", // Mon (1) - before effective_from
    "2026-11-24", // Tue (2) - before effective_from
    "2026-11-25", // Wed (3) - effective_from for m_mwf (Wed=3 -> scheduled)
    "2026-11-26", // Thu (4) - m_mwf unscheduled
    "2026-11-27", // Fri (5) - m_mwf scheduled
    "2026-11-28", // Sat (6) - m_mwf unscheduled, m_opt unscheduled
    "2026-11-29", // Sun (7) - today: m_daily scheduled awaiting, m_mwf unscheduled, m_none no schedule
  ];
  const mDaily = {
    source_id: "m_daily", title: "英语", depth: 0, state: "active", since: "2026-11-23",
    schedule: { effective_from: "2026-11-25", weekdays: [1, 2, 3, 4, 5, 6, 7] },
    days: { "2026-11-25": "c", "2026-11-26": "p", "2026-11-27": "i", "2026-11-28": "c" },
    pending_days: {},
  };
  const mMwf = {
    source_id: "m_mwf", title: "专项训练", depth: 0, state: "active", since: "2026-11-24",
    schedule: { effective_from: "2026-11-25", weekdays: [1, 3, 5] },
    days: { "2026-11-25": "c", "2026-11-27": "c", "2026-11-28": "c" }, // 11-28 bonus activity on unscheduled Saturday!
    pending_days: {},
  };
  const mOpt = {
    source_id: "m_opt", title: "摄影", depth: 0, state: "active", since: "2026-11-23",
    schedule: { effective_from: "2026-11-25", weekdays: [] },
    days: { "2026-11-26": "n", "2026-11-27": "u" }, // real recorded 'n' and explicit 'u' override 'off'
    pending_days: {},
  };
  const mNone = {
    source_id: "m_none", title: "无排期模块", depth: 0, state: "active", since: "2026-11-23",
    days: { "2026-11-25": "c" },
    pending_days: {},
  };
  const mHistory = {
    source_id: "m_hist", title: "排期变更", depth: 0, state: "active", since: "2026-11-23",
    schedule: [
      { effective_from: "2026-11-25", weekdays: [3] },
      { effective_from: "2026-11-28", weekdays: [6, 7] },
    ],
    days: {},
    pending_days: {},
  };

  // Pre-start vs historical unknown (cannot retroactively infer unscheduled before effective_from)
  assert.equal(resolveCellCode(mMwf, "2026-11-23"), "pre");
  assert.equal(resolveCellCode(mMwf, "2026-11-24"), "u"); // after since, before effective_from -> historical unknown!
  assert.equal(resolveCellCode(mMwf, "2026-11-25"), "c"); // real outcome
  assert.equal(resolveCellCode(mMwf, "2026-11-26"), "off"); // Thu not in [1,3,5] -> explicitly unscheduled
  assert.equal(resolveCellCode(mMwf, "2026-11-28"), "c"); // real outcome overrides unscheduled Sat
  assert.equal(resolveCellCode(mMwf, "2026-11-29"), "off"); // Sun unscheduled

  // Scheduled awaiting feedback on today (not 'u')
  assert.equal(resolveCellCode(mDaily, "2026-11-24"), "u"); // before effective_from -> historical unknown
  assert.equal(resolveCellCode(mDaily, "2026-11-29"), "w"); // today scheduled, no feedback yet -> awaiting

  // Explicitly unscheduled module: historical unknown before effective_from, 'off' after, real outcomes win
  assert.equal(resolveCellCode(mOpt, "2026-11-24"), "u");
  assert.equal(resolveCellCode(mOpt, "2026-11-25"), "off");
  assert.equal(resolveCellCode(mOpt, "2026-11-26"), "n");
  assert.equal(resolveCellCode(mOpt, "2026-11-27"), "u"); // explicit recorded unknown overrides 'off'
  assert.equal(resolveCellCode(mOpt, "2026-11-29"), "off");

  // No schedule source -> never fabricates 'off' or 'w'
  assert.equal(scheduleStateFor(null, "2026-11-29"), null);
  assert.equal(resolveCellCode(mNone, "2026-11-24"), "u");
  assert.equal(resolveCellCode(mNone, "2026-11-29"), "u");
  assert.equal(resolveCellCode(mNone, "2026-11-29", "2026-11-29"), "b");
  assert.equal(resolveCellCode(mNone, "2026-11-28", "2026-11-29"), "u");
  assert.equal(resolveCellCode(mOpt, "2026-11-27", "2026-11-27"), "u");

  // Multi-rule schedule transitions cleanly without rewriting earlier history
  assert.equal(resolveCellCode(mHistory, "2026-11-24"), "u");
  assert.equal(resolveCellCode(mHistory, "2026-11-25"), "w");
  assert.equal(resolveCellCode(mHistory, "2026-11-26"), "off");
  assert.equal(resolveCellCode(mHistory, "2026-11-28"), "w");

  // Analytics: completion rate denominator (decided = c + p + i) MUST NOT include 'w', 'off', or 'u'.
  const payload = {
    today: "2026-11-29",
    dates,
    summary_7d: { activity: 8, c: 6, p: 1, i: 1, u: 1, n: 1, min: null },
    summary_30d: { activity: 8, c: 6, p: 1, i: 1, u: 1, n: 1, min: null },
    daily: {},
    modules: [mDaily, mMwf, mOpt, mNone],
  };
  const agg = computeAnalytics(payload, null);
  assert.equal(agg.breakdown.decided, 8); // 6 + 1 + 1 (unchanged by schedule)
  assert.equal(agg.breakdown.decidedRate, 81); // (6 + 0.5) / 8 = 81.25 -> 81

  const pmDaily = agg.perModule.find((x) => x.source_id === "m_daily");
  assert.equal(pmDaily.decided, 4); // 2c + 1p + 1i (NOT including today's 'w' or 2 historical 'u')
  assert.equal(pmDaily.decidedRate, 63); // (2 + 0.5) / 4 = 62.5 -> 63
  assert.equal(pmDaily.w, 1);
  assert.equal(pmDaily.u, 2);
  assert.equal(pmDaily.off, 0);
  assert.equal(pmDaily.todayCode, "w");
  assert.equal(pmDaily.currentStreak, 1); // 11-28 'c' preserved while today is 'w'

  const pmMwf = agg.perModule.find((x) => x.source_id === "m_mwf");
  assert.equal(pmMwf.off, 2); // Thu 11-26 and Sun 11-29 (Sat 11-28 had real 'c')
  assert.equal(pmMwf.u, 1); // Tue 11-24 before effective_from
  assert.equal(pmMwf.trackedDays, 4); // 11-24(u), 11-25(c), 11-27(c), 11-28(c) — excludes pre(11-23) and off(11-26, 11-29)
  assert.equal(pmMwf.decided, 3);
  assert.equal(pmMwf.decidedRate, 100);
  assert.equal(pmMwf.currentStreak, 3); // Thu 'off' bridges Wed->Fri->Sat and Sun 'off' preserves current streak!
  assert.equal(pmMwf.bestStreak, 3);

  // mergeLiveData carries schedule cleanly without writing display states into days; pending row overrides 'off'
  const merged = mergeLiveData(
    {
      marker: SNAPSHOT_MARKER,
      schema_version: 1,
      timezone: "Asia/Shanghai",
      as_of: "2026-11-28T10:00:00.000Z",
      summary_7d: { activity: 1, c: 1, p: 0, i: 0, u: 0, n: 0, min: null },
      summary_30d: { activity: 1, c: 1, p: 0, i: 0, u: 0, n: 0, min: null },
      daily: {},
      modules: [
        { source_id: "m1", title: "职业发展", depth: 0, state: "active", since: "2026-11-25",
          schedule: { effective_from: "2026-11-25", weekdays: [1, 2, 3, 4, 5] }, days: {} },
        { source_id: "m2", title: "项目", depth: 1, state: "active", since: "2026-11-25",
          schedule: { effective_from: "2026-11-25", weekdays: [] }, days: {} },
      ],
    },
    [
      { title: "周末推进", status: "待入库", route_key: "project", occurred_at: "2026-11-29T11:00:00+08:00", completion_status: "complete" },
      { title: "周末部分", status: "待入库", route_key: "project", occurred_at: "2026-11-29T12:00:00+08:00", completion_status: "partial" },
    ],
    { career: "职业发展", project: "项目" },
    new Date("2026-11-29T06:00:00Z")
  );
  assert.deepEqual(merged.modules[0].schedule, { effective_from: "2026-11-25", weekdays: [1, 2, 3, 4, 5] });
  assert.equal(merged.modules[0].days["2026-11-29"], "c"); // parent keeps 'c' even with partial child, overriding weekend 'off'
  assert.equal(merged.modules[1].days["2026-11-29"], "p"); // leaf child keeps 'p', overriding 'off'
  assert.equal("2026-11-28" in merged.modules[0].days, false); // display states never written into days!

  // Rendered HTML includes distinct accessible labels for unscheduled vs pre-start vs awaiting vs historical unknown
  const html = renderHtml(payload);
  assert.ok(html.includes("明确未排") && html.includes("已排待反馈") && html.includes("状态未知") && html.includes("今天暂无记录或排期信息") && html.includes("未开始"));
  const scriptMatch = html.match(/<script>([\s\S]*?)<\/script>/);
  assert.ok(scriptMatch);
  assert.doesNotThrow(() => new Function(scriptMatch[1]));
});

test("live M12 fields preserve legacy stats and fail closed on untrusted projection data", () => {
  const ref = "dailytrack:focus:v1:2026-12-09:2:00000000-0000-4000-8000-000000000004";
  const now = new Date("2026-12-09T09:00:30.000Z");
  const day = "2026-12-09";
  const history = "2026-12-08";
  const plan = {
    schema_version: 1, marker: "DAILYTRACK_ELASTIC_PLANNING_V1", date: day, timezone: "Asia/Shanghai",
    as_of: "2026-12-09T09:00:20.000Z", day_mode: "rest_pm", plan_revision: 2,
    focus: { delivery_id: ref.split(":").at(-1), label: "Approved title", evidence_ref: ref },
    focus_status: "complete", warnings: [],
  };
  const base = { timezone: plan.timezone, as_of: "2026-12-09T09:00:00.000Z",
    daily: { [history]: { c: 1 } }, summary_30d: { activity: 1, c: 1 } };
  const past = { ...plan, date: history, day_mode: "rest", focus_status: "rest", focus: null, plan_revision: null };
  const advice = [{ title: plan.focus.label, target_date: day, bullets: ["Approved action"] }];
  const legacy = mergeLiveData(base, [], {}, now, advice);
  const data = mergeLiveData({ ...base, planning: { ...plan, secret: "not for export",
    focus: { ...plan.focus, extra: "not for export" } }, planning_days: { [history]: past },
    render_at: "untrusted" }, [], {}, now, advice);
  assert.deepEqual(data.planning, plan);
  assert.deepEqual(data.planning_days, { [history]: past, [day]: plan });
  assert.equal(data.render_at, undefined);
  assert.equal(data.advice.title, plan.focus.label);
  assert.equal(mergeLiveData({ ...base, planning: plan }, [], {}, now, null).advice, null);
  for (const key of ["summary_30d", "summary_7d", "daily", "modules", "entries"]) {
    assert.deepEqual(data[key], legacy[key]);
  }
  for (const invalid of [
    { ...plan, as_of: "2026-12-08T09:00:20.000Z" },
    { ...plan, as_of: "2026-12-09T09:00:40.000Z" },
    { ...plan, schema_version: 99 }, { ...plan, warnings: undefined },
    { ...plan, warnings: ["private text"] },
    { ...plan, focus: { ...plan.focus, evidence_ref: "private notes" } },
  ]) {
    const result = mergeLiveData({ ...base, planning: invalid, planning_days: { [day]: invalid } }, [], {}, now, advice);
    assert.equal(result.planning, undefined);
    assert.equal(result.planning_days, undefined);
    assert.deepEqual(result.advice, legacy.advice);
    assert.deepEqual(result.daily, legacy.daily);
  }
  const staleAdvice = [{ ...advice[0], title: "Previous focus" }];
  assert.equal(mergeLiveData({ ...base, planning: plan }, [], {}, now, staleAdvice).advice, null);
  const rest = { ...past, date: day };
  const restWidget = mergeLiveData({ ...base, planning: rest }, [], {}, now, advice);
  assert.equal(restWidget.planning.focus_status, "rest");
  assert.equal(restWidget.advice, null);
});
