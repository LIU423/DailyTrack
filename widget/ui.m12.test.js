import assert from "node:assert/strict";
import test from "node:test";
import { buildDemoPayload, computeAnalytics } from "./core.js";
import { buildM12SyntheticPayload, loadM12Cases } from "./m12_fixture.js";
import {
  ELASTIC_PLANNING_MARKER,
  evaluateDayPlanning,
  evaluateTodayPlanning,
  renderHtml,
  validatePlanningProjection,
} from "./ui.js";

test("all 10 frozen M12-A projection cases match expected use_for_today decisions", () => {
  const cases = loadM12Cases();
  assert.equal(cases.length, 10);
  for (const item of cases) {
    const res = evaluateTodayPlanning(item.projection, item.render_at);
    assert.equal(res.valid, true, `case ${item.case} should validate schema`);
    assert.equal(res.useForToday, item.use_for_today, `case ${item.case} useForToday mismatch`);
  }
});

test("evaluateTodayPlanning rejects future as_of, stale as_of, cross-midnight timezone drift, unknown version, and missing or inconsistent fields", () => {
  const base = {
    schema_version: 1,
    marker: ELASTIC_PLANNING_MARKER,
    timezone: "Asia/Shanghai",
    as_of: "2025-07-03T10:00:00Z",
    date: "2025-07-03",
    day_mode: "work",
    plan_revision: 1,
    focus: {
      delivery_id: "00000000-0000-4000-8000-000000000010",
      label: "提交样例报告",
      evidence_ref: "dailytrack:focus:v1:2025-07-03:1:00000000-0000-4000-8000-000000000010",
    },
    focus_status: "complete",
    warnings: [],
  };

  // Future as_of even on same local day -> hidden
  const futureAsOf = evaluateTodayPlanning(base, "2025-07-03T09:59:59Z");
  assert.equal(futureAsOf.useForToday, false);
  assert.equal(futureAsOf.reason, "future_as_of");

  // Cross-midnight in Asia/Shanghai: 2025-07-03T15:30Z is 23:30 CST (same day), 2025-07-03T16:05Z is 2025-07-04 00:05 CST (next day -> stale)
  assert.equal(evaluateTodayPlanning(base, "2025-07-03T15:30:00Z").useForToday, true);
  assert.equal(evaluateTodayPlanning(base, "2025-07-03T16:05:00Z").useForToday, false);

  // Stale as_of from yesterday even if date field says today -> hidden
  const staleAsOf = { ...base, as_of: "2025-07-02T15:00:00Z" };
  assert.equal(evaluateTodayPlanning(staleAsOf, "2025-07-03T11:00:00Z").useForToday, false);

  // Unknown schema version or marker -> invalid & hidden
  assert.equal(evaluateTodayPlanning({ ...base, schema_version: 2 }, "2025-07-03T11:00:00Z").useForToday, false);
  assert.equal(evaluateTodayPlanning({ ...base, marker: "OTHER" }, "2025-07-03T11:00:00Z").useForToday, false);

  // Missing required fields or invalid timezone/date/as_of -> invalid
  assert.equal(validatePlanningProjection(null).valid, false);
  assert.equal(validatePlanningProjection({ schema_version: 1, marker: ELASTIC_PLANNING_MARKER }).valid, false);
  assert.equal(validatePlanningProjection({ ...base, timezone: "Mars/Olympus" }).valid, false);
  assert.equal(validatePlanningProjection({ ...base, date: "2025-02-30" }).valid, false);
  assert.equal(validatePlanningProjection({ ...base, as_of: "2025-07-03 10:00:00" }).valid, false);

  // Inconsistent rest / focus combinations -> invalid
  assert.equal(validatePlanningProjection({ ...base, day_mode: "rest" }).valid, false);
  assert.equal(validatePlanningProjection({ ...base, focus: null, focus_status: "complete" }).valid, false);
  assert.equal(validatePlanningProjection({ ...base, focus_status: "unplanned" }).valid, false);
});

test("evaluateDayPlanning allows historical Matrix inspection while blocking future previews and null day_mode", () => {
  const cases = Object.fromEntries(loadM12Cases().map((c) => [c.case, c]));
  const renderAtJuly4 = "2025-07-04T11:00:00Z";

  // Historical valid day (2025-07-03 r2 complete) is visible on 2025-07-04
  const hist = evaluateDayPlanning(cases.revised_focus_complete.projection, "2025-07-03", renderAtJuly4);
  assert.ok(hist);
  assert.equal(hist.focus_status, "complete");

  // Future plan preview (date 2025-07-04 rendered at 2025-07-03) must stay hidden in Matrix too
  const fut = evaluateDayPlanning(
    cases.future_plan_preview.projection,
    "2025-07-04",
    cases.future_plan_preview.render_at,
  );
  assert.equal(fut, null);

  // Legacy day_mode=null returns null
  const leg = evaluateDayPlanning(
    cases.legacy_without_plan_manifest.projection,
    "2025-07-04",
    cases.legacy_without_plan_manifest.render_at,
  );
  assert.equal(leg, null);
});

test("renderHtml serializes valid inline client JS, escapes XSS in focus labels, and keeps legacy demo intact", () => {
  const payload = buildM12SyntheticPayload("revision_one_complete");
  payload.planning = {
    ...payload.planning,
    focus: {
      ...payload.planning.focus,
      label: "</script><img src=x onerror=alert(1)>",
    },
  };
  const html = renderHtml(payload, {
    analyticsFnSource: computeAnalytics.toString().replace(/<\//g, "<\\/"),
  });
  assert.ok(!html.includes("</script><img"));
  assert.ok(html.includes("\\u003c/script>"));
  const m = html.match(/<script>([\s\S]*?)<\/script>/);
  assert.ok(m);
  assert.doesNotThrow(() => new Function(m[1]));

  const legacyHtml = renderHtml(buildDemoPayload(), {
    analyticsFnSource: computeAnalytics.toString().replace(/<\//g, "<\\/"),
  });
  const mLegacy = legacyHtml.match(/<script>([\s\S]*?)<\/script>/);
  assert.ok(mLegacy);
  assert.doesNotThrow(() => new Function(mLegacy[1]));
});

test("range_rest_hides_prior_plan keeps full rest day separate from voluntarily logged activity and stats", () => {
  const payload = buildM12SyntheticPayload("range_rest_hides_prior_plan");
  assert.equal(payload.today, "2025-06-30");
  assert.equal(payload.planning.day_mode, "rest");
  assert.equal(payload.planning.focus, null);
  assert.ok(Array.isArray(payload.entries["2025-06-30"]));
  assert.equal(payload.entries["2025-06-30"].length, 1);
  assert.match(payload.entries["2025-06-30"][0].title, /自主慢跑/);

  const agg = computeAnalytics(payload, null);
  const june30 = agg.dailySeries.find((d) => d.date === "2025-06-30");
  assert.ok(june30);
  assert.equal(june30.c, 1);
  assert.equal(june30.active, true);
});
