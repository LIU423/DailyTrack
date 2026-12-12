<div align="center">
  <img src="./src/life_os/_notion_icon.png" alt="DailyTrack" width="64" height="64" />
  <h1>DailyTrack · Write your journal. AI organizes it.</h1>
  <p><strong>Send your journal to Dot or your usual AI assistant. It sorts the day’s activities into your categories and suggests a next step based on your goals.</strong><br />With reminders and dashboard sync set up, your assistant can remind you in the morning and you can see the same suggestion on your dashboard.</p>
  <p><strong>English</strong> · <a href="./README.zh-CN.md">简体中文</a> · <a href="./README.zh-TW.md">繁體中文</a> · <a href="./README.ja.md">日本語</a></p>
  <p>
    <a href="#manual-setup"><img src="https://img.shields.io/badge/Python-3.12-1b4332?style=flat-square" alt="Python 3.12" height="20" /></a>
    <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-475569?style=flat-square" alt="MIT License" height="20" /></a>
  </p>
</div>

<p align="center"><a href="#try-one-entry">Your first message</a> · <a href="#features-in-detail">Features in detail</a> · <a href="#manual-setup">Manual setup</a> · <a href="#web-dashboard-demo">Web dashboard demo</a></p>

<p align="center">
  <a href="./docs/images/demo-desktop-en.gif"><img src="./docs/images/demo-desktop-en.gif" width="800" alt="Desktop view of trends, the activity matrix and daily details" /></a>
  <br />
  <sub>Web dashboard demo with fictional entries, daily suggestions and trends</sub>
</p>

## Try one entry

Send this short fictional entry to **Dot or your usual AI assistant**.

```text
Walk me through the current English README at https://github.com/LIU423/DailyTrack.
Here’s a fictional journal entry. “My application materials are ready. I’ll wait for a friend to check
my résumé before applying. I walked over 7,000 steps after dinner.”
Show me a draft organized by category, activity and progress. Suggest one thing for tomorrow.
If you have terminal access, ask before using the temporary example under Manual setup
to save just the walk and open walk.html. Otherwise give me the steps.
Tell me how far you actually got. Don’t connect accounts or use my regular database.
```

You can also [run the example yourself](#manual-setup). Open `walk.html` and look for `Walking` and the note under **近期记录与时间流** (recent entries). The local HTML interface is in Simplified Chinese.

## Features in detail

### 1. Turn a journal entry into a structured log

**Your journal on Tuesday evening**

> Finally got my application materials together. I’ll wait for a friend to check my résumé before I apply, so I called it a night. Went for a walk after dinner and somehow got in over 7,000 steps. Oh, and I did 15 minutes of strength training too.

**Your assistant’s draft for Tuesday**

| Category | Activity | Progress |
| --- | --- | --- |
| Personal development → Job search | Prepare application materials | Ready, awaiting feedback. Haven’t applied yet. |
| Exercise → Walking | Walked over 7,000 steps | Done |
| Exercise → Strength training | Trained for 15 minutes | Done |

There’s no form to fill in. Your assistant uses your existing categories and leaves English practice blank because you didn’t mention it. “Over 7,000 steps” stays an estimate, and a note about 15 minutes of exercise doesn’t add a timed session. Once you approve the draft, an assistant with local access can follow the [entry guide](docs/AGENT_INTAKE_SOP.md) to check for duplicates, save the activities and generate a fresh report.

> Actually, the workout was on Monday. I also explained a problem in English that day. Could you add that?

Have the assistant check both dates first. It can move the saved workout back to Monday with `activity.correct` and add the English practice only if it’s missing. If several entries match, clarify which one to change. When you later say “I just applied,” log that on the actual submission date and keep Tuesday’s preparation.

### 2. Plan tonight and get a reminder tomorrow

**Tuesday evening.** You tell your assistant that finding a job is your priority this week, but you’re waiting for feedback on your résumé. It can suggest a way to make progress while you wait.

> Tomorrow, prepare a project story for an interview. Pick a problem you solved and write down what made it hard and what you did. Save the résumé edits until you hear back.

**Wednesday morning.** Your assistant reminds you at the time you chose. Open the dashboard on your phone to see the same priority and action steps.

> Good morning! Start with one project today. What problem did you solve, and how did you solve it?

Set up morning and evening tasks in an assistant that supports scheduling. Follow the [assistant workflow](docs/NOTION_WORKFLOW.md) to authorize publishing. When you submit your evening entry, the assistant can save one priority and 1–5 actions in Notion’s Advice data source. The morning assistant and web dashboard both look up the card by date. Tomorrow’s card won’t replace a valid card for today ahead of time. You can also keep suggestions in chat.

### 3. Set your own rules for work and rest

> I’m taking tomorrow afternoon off. I only have ten minutes in the morning. Make the interview story two sentences, or leave the morning open if I’m still tired.

Change the rules whenever you like. You can share your energy, mood or the weather, or let your assistant use authorized tools to check. Keep dependencies such as “wait for feedback → revise résumé → apply” and decisions such as “put the English exam on hold” on your own list. Pick just the next step for today. Bring the relevant rules and list to a new chat.

The [plan file](docs/ELASTIC_PLANNING_CONTRACT.md) lets you set a weekly pattern of workdays, full days off, mornings off or afternoons off. Every day defaults to work. A date or range overrides the weekly pattern, so you can swap Sunday’s day off for Saturday or take three days off in a row. Check changes with `planning preview` and update an existing file with `planning apply` after approval.

### 4. Let your categories grow with you

> From now on, put spoken English under Personal development → English, separate from coding practice. Leave past entries alone.

Personal development is a **module**. English and Job search are **submodules**. Explaining a problem in English is an **activity**. One completed activity anywhere in a parent’s branch, including the parent itself, can mark its matrix cell complete for that day. Check the Job search entries to see whether you applied.

Start with a few broad categories. If photography keeps coming up in your journal, your assistant can suggest a separate category during the Friday review based on recent entries it has permission to read. You decide separately whether to create the category and whether to move older entries.

With your approval and local access, your assistant can use `module` commands to create, rename, move or configure modules. Each module you log to needs its own activity types. Children don’t inherit definitions. Existing categories can use their active configuration. [Commands and examples](docs/CONTRACTS.md#m2-module-commands-and-queries) · [Sample configuration](examples/module-config.synthetic.json)

### 5. Get a Friday review from the entries you already wrote

Add the [Friday review template](docs/NOTION_WORKFLOW.md) to your morning task. It guides your assistant through the seven full days from last Friday through Thursday. Suppose you added “Got the feedback on Thursday, made the edits and applied.” Your review might look like this.

> **Progress** · Materials ready Tuesday. Résumé revised and application submitted Thursday.
>
> **Bottleneck** · The final edits had to wait for feedback.
>
> **Try next week** · When you send a résumé for review, pick an interview story to work on while you wait.

Late entries count toward the day they happened. Missing feedback stays unknown. The review skips completion percentages when there isn’t enough evidence.

### 6. Zoom out from a single day to a month

**Local HTML** covers 7 or 30 days. In the seven-day activity matrix (活动节律), click Monday for the workout and English practice, then Tuesday for the walk and application prep. Clear the date filter and select Job search to find the day you applied. [See a sample matrix](docs/images/dashboard-rhythm.png)

**On the web dashboard**, switch the Matrix between 7, 14 and 30 days. In Insights, select English to see which weekdays you tended to practice over the last 30 days. Compare the last 7 days with the last 30 before deciding whether to change your routine.

### 7. Keep rest days open and see when your focus is done

A full day off hides the original focus. Log a walk if you like. Nothing automatically rolls over to tomorrow. Workdays and half days have room for one focus.

- **Module schedule.** The matrix distinguishes an unscheduled day, a scheduled day awaiting feedback and an activity you explicitly skipped.
- **Daily focus.** Once you connect and sync the plan to the web dashboard, an intentionally empty focus is “Unplanned”. Insufficient evidence gives “Unknown”. “Not done” requires explicit confirmation.
- **Checkmark.** If you change “write the full story” to “write two sentences,” have your assistant link your confirmed completion to the new revision for that day. The web card lights up after the activity is saved within the approved reporting scope and synced. Other job search activity, earlier revisions and pending Inbox entries won’t count.

### 8. Check your phone and keep your own copy

Activities live in a local SQLite database. You can read the HTML report offline and export backups. For access on the go, follow the [deployment guide](widget/README.md) to set up the read-only web dashboard and add it to your home screen.

Even while your computer is offline, the dashboard can show recent entries staged in Notion Inbox and flag those awaiting import. Check their import status after your computer syncs. You control which modules to publish, what names to show and which sensitive categories to exclude. Anything sent to an online assistant or Notion leaves your device.

<p align="center">
  <a href="./docs/images/demo-mobile-en.gif"><img src="./docs/images/demo-mobile-en.gif" width="252" alt="Mobile overview and daily focus card" /></a>
  <br />
  <sub>Mobile dashboard with fictional data</sub>
</p>

## Manual setup

Start in the repository root. If you need the source, extract a downloaded copy or use Git.

```sh
git clone https://github.com/LIU423/DailyTrack.git
cd DailyTrack
```

Activate an isolated **Python 3.12** environment, then install DailyTrack. With Conda, run `conda env create -f environment.yml` followed by `conda activate dailytrack`. Local reports work without Node.js or Notion.

```sh
python -m pip install -e .
```

<details>
<summary>Run the fictional walk example and generate walk.html</summary>

Run `python` from the repository root. Paste the whole block into the Python prompt. Each run creates a temporary directory just for these commands. Open the path printed at the end and find `Walked over 7,000 steps` under `Walking`. Type `exit()` to return to the terminal.

```python
import json, os, subprocess, sys, tempfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4

folder = Path(tempfile.mkdtemp(prefix="dailytrack-demo-"))
env = dict(os.environ, LIFE_OS_DATA_DIR=str(folder), LIFE_OS_TIMEZONE="Asia/Shanghai")
def run(*args, data=None):
    cmd = [sys.executable, "-X", "utf8", "-m", "life_os", "--json", *args]
    return json.loads(subprocess.check_output(cmd, env=env, input=data))["result"]

setup = run("setup")
mid = run("module", "create", "Walking")["id"]
config = "examples/module-config.synthetic.json"
event = json.loads(Path(config).read_text(encoding="utf-8"))["event_types"][0]
revision = run("module", "configure", mid, config)["revision"]
now = datetime.now().astimezone().isoformat()
entry = {
    "schema_version": 1, "command_id": str(uuid4()), "command_type": "activity.record",
    "issued_at": now, "provenance": {"channel": "manual", "client_id": "demo", "actor": "demo"},
    "payload": {"module_id": mid, "event_type_id": event["id"], "definition_revision": revision,
                "occurred_at": now, "completion_status": "complete", "evidence_status": "unknown",
                "fields": {"note": "Walked over 7,000 steps"}}
}
saved = run("submit", "-", data=json.dumps(entry).encode())
report = run("report", "html", str(folder / "walk.html"))
print(folder / "walk.html")
```

</details>

### Start your own journal

```sh
python -m life_os setup
```

The first run creates `life-os.sqlite3` and `dailytrack.html` in `~/.personal-life-os`. A new local database has no preset modules. Tell your assistant what to set up first, such as Exercise → Walking. You can also use `module create` and `module configure` yourself, then send an [activity command](docs/CONTRACTS.md#m3-records-and-corrections) with `submit`.

- **Location and dates.** To choose a directory outside the repository, set `LIFE_OS_DATA_DIR` for all commands in your shell. `setup --data-dir` applies to that run only. Set `LIFE_OS_TIMEZONE` to change the default report zone of `Asia/Shanghai`.
- **Reports and moving computers.** HTML is a static snapshot with personal details. Run `python -m life_os report html ../review-01.html` with a fresh filename each time. Keep reports and databases out of Git. Before moving or starting over, back up with `exchange export` and save plans and sync settings separately. For a full restore, initialize an empty database in a new directory and check `exchange import` with `--dry-run`. Keep the original until you’ve verified the restore. [Backup and restore](docs/CONTRACTS.md#m6-local-snapshot-exchange-format-1)

## Web dashboard demo

For a preview with **Node.js 22+**, run this from the repository root. No Python or account required.

```sh
node widget/dev.js --demo
```

Open [completed focus](http://127.0.0.1:8787/?m12=revised_focus_complete&lang=en) or [full day off](http://127.0.0.1:8787/?m12=range_rest_hides_prior_plan&lang=en) and switch from Overview to Matrix. This uses separate fictional data, including Chinese sample labels. It won’t show your `walk.html` entry. If your host app offers a browser sidebar, you can open the links there too. Stop the demo with `Ctrl+C`.

## Optional sync with Notion

1. Follow the [setup guide](docs/NOTION_SETUP.md) to prepare private Inbox, Modules and Daily Summary data sources. Run `python -m life_os setup --notion` to generate local settings and read-only prompts. Live sync starts disabled. Configure the token and `live_enabled`, preview a pull with test data, then authorize writes using the [assistant workflow](docs/NOTION_WORKFLOW.md).
2. The assistant stages sanitized activities in **Inbox** using approved category mappings. After a local `notion pull` or `notion sync` imports a row, check for `已入库` (imported) and its command ID. Inbox doesn’t copy the journal or row title into local notes. Correct imported activities locally.
3. `notion sync` also publishes approved summaries. Configure Widget State and the read-only PWA using the [deployment guide](widget/README.md). Focus cards require `planning_manifest`. To confirm a focus through Inbox, upgrade its schema and include the focus reference from the plan preview. Written suggestions can use the optional Advice source. Pending entries may appear before import. Check the actual page to verify updates. The setup guide includes optional Windows scheduling after a successful manual sync.

<details>
<summary>Create categories through Inbox or migrate older entries</summary>

By default, Inbox uses existing mappings. To add a module or submodule, authorize the schema upgrade, run `notion upgrade-inbox` and separately enable `inbox.auto_promote`. Regenerate the assistant prompts. Confirm the name, parent and new route. Importing an approved `module.promote` creates the module, configures an activity type and registers the route. Leave `migrate_source_ids` empty to create only. Migration needs separate approval and a backup first. Selected activities get new IDs and lose their old revisions. [Requirements](docs/CONTRACTS.md#可选模块提升与历史回填)

</details>

## FAQ

**Do I need Notion?** No. The local commands and HTML work independently. Remove sensitive details before sending anything to an online assistant or Notion.

**Can I use a chat-only assistant?** It can draft the entries and help plan tomorrow. You or an authorized assistant need to run the commands to save them locally.

**Why is my entry missing?** Check the data directory and occurrence date with `python -m life_os activity list`. Submit a draft or import a pending row first. For saved entries, open a fresh report or check the web dashboard’s sync time and scope. Running `setup` again won’t refresh an existing report.
