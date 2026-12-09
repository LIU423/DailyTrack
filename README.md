# DailyTrack

[![License: MIT](https://img.shields.io/badge/License-MIT-2d5a3c?style=flat-square)](LICENSE)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776ab?style=flat-square&logo=python&logoColor=white)
![Node.js 22+](https://img.shields.io/badge/Node.js-22%2B-339933?style=flat-square&logo=node.js&logoColor=white)
![Storage: Local-first SQLite](https://img.shields.io/badge/Storage-Local--first%20SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)
![PWA: Zero-dep · 4 Locales](https://img.shields.io/badge/PWA-Zero--dep%20%C2%B7%204%20Locales-2d5a3c?style=flat-square)

**English** | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md)

I wanted to keep those few lines of daily check-ins without filling out a form for every small thing. DailyTrack connects natural-language check-ins in ChatGPT, a headless Notion bridge, your local SQLite source of truth, and a full-screen phone/desktop PWA—keeping unscheduled days, rest days, missing feedback, partial progress, and explicit misses cleanly separated. You can also run it 100% locally offline at any time.

[How a Day Works](#how-a-day-works) · [Set Up with Dot / AI Assistant](#set-up-with-dot-or-your-ai-assistant-recommended) · [Try the Synthetic Demo](#try-the-synthetic-demo) · [Manual Setup from Scratch](#manual-setup-from-scratch) · [Backup & Privacy Boundaries](#backup--privacy-boundaries) · [Documentation Index](#documentation-index)

<table>
  <tr>
    <td width="70%" valign="top">
      <img src="docs/images/demo-desktop-en.gif" alt="DailyTrack Desktop Web Dashboard walkthrough (synthetic data)" />
      <br />
      <sub>Desktop web view: Overview, 30d Trend, Matrix &amp; Day Detail, Insights, and Elastic Planning (light &amp; dark)</sub>
    </td>
    <td width="30%" valign="top">
      <img src="docs/images/demo-mobile-en.gif" alt="DailyTrack Mobile PWA walkthrough (synthetic data)" />
      <br />
      <sub>Installable Mobile PWA: 4-tab bottom navigation, Focus card &amp; theme toggle</sub>
    </td>
  </tr>
</table>

<details>
<summary>View pure-local offline HTML report screenshots (no Node.js or cloud required)</summary>

![DailyTrack local offline HTML report desktop view (synthetic data)](docs/images/dashboard-desktop.png)

<table>
  <tr>
    <td width="66%" valign="top">
      <img src="docs/images/dashboard-rhythm.png" alt="Local offline HTML report 7-day rhythm matrix and module list (synthetic data)" />
      <br />
      <sub>Single-file offline HTML report: 7/30d switch, duration chart / activity rhythm matrix, and subtree filtering</sub>
    </td>
    <td width="34%" valign="top">
      <img src="docs/images/dashboard-mobile.png" alt="Local offline HTML report mobile view (synthetic data)" />
      <br />
      <sub>Narrow/mobile offline view with zero external network requests</sub>
    </td>
  </tr>
</table>

</details>

## How a Day Works

In the morning, you check today's schedule and single core focus. In the evening, you send a few lines of natural-language check-in in ChatGPT:

> Listened to a 25-minute English podcast today—done; only did half the warm-up for training; finished today's focus "Publish one-page overview"; nothing else scheduled.

Your check-in stages in your private Notion `Inbox`. On schedule, your local machine validates, deduplicates, and writes the confirmed facts into local SQLite, then publishes allowlisted sanitized summaries and a 30-day state snapshot back to Notion. The next morning—and throughout the day—your phone and desktop PWA shows today's focus, live activity records, and 30-day trends.

- **Changing focus never rewrites history**: If you revise today's focus, earlier receipts stay attached to their original date and plan revision. Only a confirmed activity receipt matching the active revision lights up today's focus—plans alone never count as completion.
- **No streak guilt**: Rest days, unscheduled items, missing feedback (`unknown`), partial progress (`partial`), and explicit misses (`incomplete`) stay distinct, with zero automatic carryover debt the next day.
- **Local SQLite remains the single source of truth**: Notion acts strictly as a headless bridge; ChatGPT daily advice stays in the presentation layer and is never written back into SQLite.

```mermaid
flowchart LR
    B["ChatGPT / Notion MCP\n(Natural-language check-ins & advice)"] -->|"Stage Inbox / Advice"| C["Headless Notion Bridge\n(Inbox / Modules / Summary / Advice / Widget State)"]
    C -->|"Scheduled local notion sync\n(validate & dedupe)"| D["Local SQLite\n(Single Source of Truth)"]
    D -->|"Allowlisted sanitized projection\n& 30d state snapshot"| C
    C -->|"Read-only sanitized view"| F["Phone & Desktop PWA\n(Cloudflare Workers / Vercel)"]
    A["CLI / Local AI Assistant\n(Direct local option)"] -->|"submit"| D
    D -->|"report html"| E["Single-File Offline HTML Report"]
```

## Set Up with Dot or Your AI Assistant (Recommended)

The fastest way to get everything working is to let **Dot in the ChatGPT app** (or another AI assistant with local terminal and file access, such as **Codex**, **Claude Code**, or **Antigravity**) walk through the setup with you. Copy and send the prompt below—it checks your machine, connects Notion and the PWA, and verifies the whole loop with a test check-in:

```text
Please help me set up the complete DailyTrack daily workflow: check today's focus and rest schedule in the morning, submit natural-language check-ins in ChatGPT in the evening, stage check-ins in Notion Inbox, periodically validate and write them into local SQLite on my machine, and view today's status and 30-day history in the phone and desktop PWA.

Use the official repository https://github.com/LIU423/DailyTrack and follow its current README and companion docs.

1. Inspect and install. First check my machine's Git, Python 3.12, and whether I already have the official repository, data directory, Notion config, sync task, or PWA. If this is a fresh setup, start by cloning the repo, preparing an isolated Python environment, installing DailyTrack, and initializing local SQLite. If parts already exist, verify and continue without overwriting existing records, configs, or tasks.

2. Configure tracking and planning. Follow the repository docs to configure private Notion Inbox, Modules, Daily Summary, Advice, and Widget State, and generate the project, morning, evening, Friday, and elastic planning templates. Ask me in one batch for the decisions I need to make: timezone, modules, recurring rest days, and tracking scope.

3. Wire up sync and the dashboard. Dry-run local sync first and verify the sync scope, then set up scheduled sync supported by my OS and connect or deploy the read-only PWA. Complete all safe local steps directly. Whenever login, Notion authorization, secrets, enabling a scheduled task, or cloud deployment requires my action, group those steps clearly for me.

4. Verify the full loop. Using an isolated test config and a single synthetic check-in, verify ChatGPT submission, Notion Inbox staging, local SQLite intake, idempotent deduplication on re-run, Widget State update, and live PWA rendering. Also verify that today's focus or rest schedule displays properly.

At the end, tell me where to submit evening check-ins, where to check today's focus in the morning, how to open the PWA on my phone, and when automatic sync runs. List any steps that still need my action or remain unverified.
```

## Try the Synthetic Demo

Want to click through the dashboard before setting anything up? Requires only **Node.js 22+**—no Python install, no Notion account or token, and zero access to any personal database:

```sh
node widget/dev.js --demo
```

Open the [local demo dashboard](http://127.0.0.1:8787/?lang=en) to browse **Overview**, **Matrix**, **Insights**, and **Log** across light/dark themes and four UI locales (`zh-CN`, `zh-TW`, `en`, `ja`). To load the bundled self-hosted SIL OFL fonts locally, run `node widget/scripts/prepare-fonts.mjs` once first. *(Note: the UI switches across all four locales; the bundled sample entries in `widget/core.js` are in Simplified Chinese, while the English preview GIFs above use localized synthetic labels.)*

Open either synthetic Elastic Planning scenario and switch between **Overview** and **Matrix**:

- [Focus completed](http://127.0.0.1:8787/?m12=revised_focus_complete&lang=en)
- [Full rest day](http://127.0.0.1:8787/?m12=range_rest_hides_prior_plan&lang=en) (rest days are never counted as failures, and voluntary activities remain visible)

## Manual Setup from Scratch

Prefer to set things up by hand? Follow the four steps below in order. **Step 1 alone gives you a working local tracker and offline dashboard**; Steps 2–4 layer on ChatGPT check-ins, automatic sync, and the phone PWA.

| What You Want | Prerequisites | How You Log | How You Review | Data Leaves Your Machine? |
| --- | --- | --- | --- | --- |
| **Full Daily Loop (Steps 1–4)** | Python 3.12 + Private Notion + ChatGPT + Cloudflare Workers / Vercel | Natural-language check-ins in ChatGPT → Notion Inbox → local `notion sync` | Phone & desktop PWA + local offline HTML | Only allowlisted sanitized fields & optional `Advice` |
| **Local + Elastic Planning** | Python 3.12 | v1 JSON manifest + confirmed check-ins | Local `planning preview` (syncs to PWA if enabled) | No by default |
| **Pure Local Offline (Step 1 only)** | Python 3.12 | CLI or local AI assistant | Single-file offline HTML / terminal summary | No, 100% offline |

### 1. Install and Open Your Local Dashboard

Clone `LIU423/DailyTrack`, create and activate an isolated **Python 3.12** (`>=3.12, <3.13`) environment (with Conda: `conda env create -f environment.yml && conda activate dailytrack`, or your own `venv`), then run from the repository root:

```sh
python -m pip install -e .
python -m life_os setup
```

Open the `dailytrack.html` path printed in your terminal. By default, both your SQLite database (`life-os.sqlite3`) and offline report are stored outside the repository under `~/.personal-life-os` (pass `--data-dir <path>` and `--timezone <IANA_TZ>` to customize).

> Want to stay 100% local? You can stop here—either hand your evening check-in to a local AI assistant via [docs/AGENT_INTAKE_SOP.md](docs/AGENT_INTAKE_SOP.md) *(Chinese)*, or use the CLI directly (`life-os module`, `life-os submit`, `life-os analytics report`, `life-os report html`; schemas in [docs/CONTRACTS.md](docs/CONTRACTS.md)).

### 2. Connect ChatGPT and Notion

In your private Notion workspace, create and authorize three tables—`Inbox`, `Modules`, and `Daily Summary`—following the guide, then run the setup wizard to generate your local config (`live_enabled: false` by default) and read-only prompt templates (no tokens requested, no automatic sync yet):

```sh
python -m life_os setup --notion
```

Next, load the generated project entry and evening check-in templates into ChatGPT and run one read-only sync dry-run to make sure everything matches before writing real data. See [Notion Setup Guide](docs/NOTION_SETUP.md) *(Chinese)* · [ChatGPT Workflow](docs/NOTION_WORKFLOW.md) *(Chinese)*.

### 3. Test One Check-In End-to-End, Then Turn On Auto-Sync

Before turning on automation, run a quick safety check with isolated test data: submit one synthetic check-in, confirm it lands in Notion `Inbox`, run a manual sync to see it appear in local SQLite, and run sync a second time to verify it does not create a duplicate. Once that passes, set up automatic background sync on your machine. See [Sync & Scheduled Tasks](docs/NOTION_SETUP.md) *(Chinese)*.

### 4. View Today's Focus and 30-Day Trends on Your Phone

To see daily focus and rest days on your phone, set up your v1 day-plan manifest (try a local read-only preview first with `python -m life_os --json planning preview --plan examples/elastic-planning.synthetic.json --date 2025-07-03 --as-of 2025-07-03T19:00:00+08:00`), connect Notion `Advice` and the `Widget State` page, and deploy the zero-dependency read-only PWA (`widget/`) to Cloudflare Workers or Vercel. Open your one-time unlock link once (it sets an `HttpOnly; Secure` cookie and redirects to a clean `/` URL), add it to your home screen, and verify with test data that today's focus, rest days, and activity records show up cleanly. See [Elastic Planning Setup](docs/ELASTIC_PLANNING_CONTRACT.md) *(Chinese)* · [PWA Deploy & Install](widget/README.md).

## Backup & Privacy Boundaries

- **Local SQLite is the single source of truth**: Going offline, disabling Notion, or skipping the PWA never breaks local tracking, analytics, or offline HTML reports. Export SHA-256-verified single-file UTF-8 JSONL backups via `life-os exchange export <path>.jsonl` and preflight restores via `life-os exchange import <path>.jsonl --dry-run` (imported data is never executed as SQL or code).
- **Allowlisted cloud outbound**: Notion / PWA sync publishes only approved module aliases, statuses, 7/30-day totals, sanitized 30-day state codes, and approved short focus labels. Free-text notes, raw activity titles, sensitive branches/history, local module UUIDs, and raw SQLite files stay local by default. Optional ChatGPT `Advice` remains presentation-only and is never written back to SQLite.
- **Repository hygiene**: Keep personal databases, backups, local configs, generated prompts, reports, and `NOTION_TOKEN` outside Git. All screenshots, GIFs, sample configs, and demo payloads in this repository are synthetic.

## Documentation Index

| Document | Description |
| --- | --- |
| [docs/NOTION_SETUP.md](docs/NOTION_SETUP.md) *(Chinese)* | Notion data source setup, local config, sync dry-run, and silent Windows auto-sync scripts |
| [docs/NOTION_WORKFLOW.md](docs/NOTION_WORKFLOW.md) *(Chinese)* | ChatGPT / Notion MCP workflow templates, write rules, and acceptance checklist |
| [widget/README.md](widget/README.md) *(English)* | Standalone PWA local preview, secrets, Cloudflare Workers / Vercel deployment, and app installation |
| [docs/ELASTIC_PLANNING_CONTRACT.md](docs/ELASTIC_PLANNING_CONTRACT.md) *(Chinese)* | Elastic Planning v1 manifest, rest/half-day semantics, focus receipt verification, and sync contract |
| [docs/AGENT_INTAKE_SOP.md](docs/AGENT_INTAKE_SOP.md) *(Chinese)* | SOP for local AI assistants to sanitize, archive, submit daily check-ins, and refresh the offline HTML report |
| [docs/CONTRACTS.md](docs/CONTRACTS.md) *(Chinese/English)* | Command envelopes, module/record schemas, analytics semantics, Notion three-table contract, and extension rules |

[MIT License](LICENSE)
