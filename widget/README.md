# DailyTrack Standalone PWA App (Cloudflare Workers & Vercel)

Zero-dependency, four-language (`zh-CN` / `zh-TW` / `en` / `ja`), light/dark, installable full-screen Progressive Web App (PWA) for DailyTrack.

It reads **only** the whitelisted sanitized Notion tables (`Modules`, `Daily Summary`, `Inbox`, and optional `Advice`) plus the sanitized 30-day status matrix snapshot block published by local `life-os notion sync`. It never touches your local SQLite store, free-text notes, or excluded sensitive branches.

## Architecture & Views

- **`widget/core.js`**: Backend Notion fetchers, `mergeLiveData`, shared `computeAnalytics` engine, session cookie auth, and static PWA routes (`/manifest.webmanifest`, `/icon.png`, `/sw.js`).
- **`widget/ui.js`**: Pure zero-import HTML/CSS/SVG presentation layer with Warm Swiss Satin Grid styling, 4-tier self-hosted **SIL OFL 1.1** typography (`Newsreader Variable`, `JetBrains Mono Variable`, `LXGW WenKai` / `WenKai TC` / `Klee One`), and hot-reload support in `widget/dev.js`.
- **`widget/scripts/prepare-fonts.mjs`**: Reproducible zero-dependency script that downloads pinned same-origin `unicode-range` `.woff2` slices into `widget/public/fonts/` (gitignored; see `widget/FONTS_LICENSE.md`).
- **Overview (`概览`)**: Asymmetric Today Briefing Hero (`c/tracked` progress + today module chips + 7d pace + streaks), 6-metric hairline band, 30-day daily trend SVG chart (toggleable between activities and closed minutes when timing data exists), ChatGPT daily advice card (when `ADVICE_DATA_SOURCE_ID` is configured), and 14-day module rhythm roster.
- **Matrix (`矩阵`)**: Interactive `7d / 14d / 30d` module × date grid with native & subtree-rolled-up `partial` (`◧`), pre-start blank dates (`since`), focused-module summary strip, live `待入库` indicators, and two-column day detail drawer.
- **Insights (`洞察`)**: Per-module filterable Mon–Sun 30-day calendar heatmap, interactive weekday rhythm SVG chart, 5-state breakdown with 7d vs 30d pace comparison, and side-by-side module deep-dive table (measured fairly from each module's `since` date).
- **Log (`日志`)**: Module-filtered chronological feed of recent Notion Inbox entries with deep links back to Notion.

## 3-Second Local Demo (No Account Needed)

Requires Node.js 22+ (`widget/dev.js` automatically hot-reloads `widget/ui.js` on save):

```powershell
node widget/scripts/prepare-fonts.mjs   # once, downloads self-hosted SIL OFL 1.1 .woff2 slices
node widget/dev.js --demo
# Open http://127.0.0.1:8787/
# Supports ?lang=zh-CN|zh-TW|en|ja &theme=light|dark &view=overview|matrix|insights|log
```

Open the [completed focus demo](http://127.0.0.1:8787/?m12=revised_focus_complete) or the [full rest day demo](http://127.0.0.1:8787/?m12=range_rest_hides_prior_plan), then switch between Overview and Matrix. In a Codex desktop chat with a Browser panel, open the same local URL in the panel.

Run unit tests:

```powershell
node --test widget/core.test.js widget/ui.m12.test.js
```

## Environment Variables (Secrets)

Configure these as encrypted secrets on Cloudflare Workers or Vercel:

| Variable | Required | Description |
| --- | --- | --- |
| `NOTION_TOKEN` | Yes | Notion Internal Integration token scoped strictly to your DailyTrack space |
| `WIDGET_KEY` | Yes | Random 32-byte access key used to unlock your personal PWA session |
| `INBOX_DATA_SOURCE_ID` | Yes | Notion `Inbox` data source ID (for live `待入库` overlay while PC is off) |
| `WIDGET_STATE_PAGE_ID` | Yes | Notion page ID hosting the sanitized `DAILYTRACK_WIDGET_SNAPSHOT_V1` code block |
| `WIDGET_SNAPSHOT_BLOCK_ID` | Optional | Direct block ID of the snapshot block (auto-discovered under `WIDGET_STATE_PAGE_ID` if omitted) |
| `ADVICE_DATA_SOURCE_ID` | Optional | Notion `Advice` data source ID for displaying ChatGPT daily action advice |
| `ROUTE_MAP` | Optional | Sanitized route-to-alias mapping, e.g. `career=Career,english=English` |

## Deploy to Cloudflare Workers

```powershell
cd widget
node scripts/prepare-fonts.mjs
npx wrangler login
npx wrangler secret put NOTION_TOKEN
npx wrangler secret put WIDGET_KEY
npx wrangler secret put INBOX_DATA_SOURCE_ID
npx wrangler secret put WIDGET_STATE_PAGE_ID
npx wrangler secret put ADVICE_DATA_SOURCE_ID   # optional
npx wrangler secret put ROUTE_MAP               # optional
npx wrangler deploy
```

## Deploy to Vercel

1. Import this repository in Vercel and set **Root Directory** to `widget`.
2. Add the environment variables above in Vercel Project Settings.
3. Deploy — `vercel.json` routes all PWA paths (`/`, `/icon.png`, `/manifest.webmanifest`, `/sw.js`, `/auth`, `/logout`) to `api/index.js`.

## Install as a Standalone App (Phone & Desktop)

1. Open your deployed one-time unlock link once in your browser: `https://<your-host>/?k=<WIDGET_KEY>` (or visit `https://<your-host>/` and enter `WIDGET_KEY` on the unlock screen).
2. The server sets an `HttpOnly; Secure; SameSite=Lax` session cookie and immediately redirects to the clean `/` URL (removing `?k=` from the address bar).
3. Install to your device:
   - **Android (Chrome / Edge)**: Browser menu → **Add to Home screen / Install app**.
   - **iOS (Safari)**: Share icon → **Add to Home Screen**.
   - **Windows / macOS (Chrome / Edge)**: Address bar install icon → **Install DailyTrack**.

For a live focus card, configure the approved local manifest, Advice source, and Widget State destination. See the [elastic planning contract](../docs/ELASTIC_PLANNING_CONTRACT.md#m12-c-本机写入与同步).

## Security, Privacy & Future Extensions

- Read-only presentation layer: the PWA never writes directly to SQLite or mutates Notion facts.
- Private headers on every data response: `Cache-Control: private, no-store, max-age=0`, `X-Robots-Tag: noindex, nofollow`, `Referrer-Policy: no-referrer`, and strict CSP.
- Future NFC / Shortcuts trigger intake is intentionally out of scope for this read-only app and remains separated behind the opaque non-secret trigger boundary documented in [`docs/CONTRACTS.md`](../docs/CONTRACTS.md#extension-rule).
