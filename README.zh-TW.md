<div align="center">
  <img src="./src/life_os/_notion_icon.png" alt="DailyTrack" width="64" height="64" />
  <h1>DailyTrack · 照常寫日記，AI 自動幫你整理</h1>
  <p><strong>把日記傳給 Dot 或常用的 AI 助手。它會依你的分類整理今天的紀錄，再配合你的目標建議明天做什麼。</strong><br />設定好定時提醒和看板同步後，隔天早上助手會提醒你，看板上也能看到同一份建議。</p>
  <p><a href="./README.md">English</a> · <a href="./README.zh-CN.md">简体中文</a> · <strong>繁體中文</strong> · <a href="./README.ja.md">日本語</a></p>
  <p>
    <a href="#手動安裝"><img src="https://img.shields.io/badge/Python-3.12-1b4332?style=flat-square" alt="Python 3.12" height="20" /></a>
    <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-475569?style=flat-square" alt="MIT License" height="20" /></a>
  </p>
</div>

<p align="center"><a href="#先試記一筆">傳給助手的第一句話</a> · <a href="#詳細功能">詳細功能</a> · <a href="#手動安裝">手動安裝</a> · <a href="#網頁看板示範">網頁看板示範</a></p>

<p align="center">
  <a href="./docs/images/demo-desktop-zh-tw.gif"><img src="./docs/images/demo-desktop-zh-tw.gif" width="800" alt="電腦版的近期趨勢、活動矩陣與每日明細" /></a>
  <br />
  <sub>網頁看板示範 · 用虛構資料查看每日建議、活動紀錄和近期變化</sub>
</p>

## 先試記一筆

把下面這段傳給 **Dot 或你常用的 AI 助手**，先用一小段虛構日記試試。

```text
請依照 https://github.com/LIU423/DailyTrack 目前的繁體中文 README 帶我試用。
這是我的模擬日記。「今天終於備齊了應徵資料，等朋友看完履歷再投。晚餐後散步走了七千多步。」
請依分類、活動和進度整理成紀錄，先給我看草稿，再建議明天先做什麼。
如果能使用本機終端機，請先徵得我同意，依「手動安裝」的暫存範例只存散步這一筆，並開啟 walk.html。
否則請提供操作步驟。請說明實際完成了哪一步。不要連結帳號或使用我平常的資料庫。
```

你也可以[手動執行範例](#手動安裝)。開啟 `walk.html`，在「近期记录与时间流」找到 `Walking` 和散步備註。本機 HTML 介面使用簡體中文。

## 詳細功能

### 1. 照常寫日記，AI 自動整理成結構化紀錄

**你在週二晚上寫下的日記**

> 今天總算把應徵資料都備齊了。想等朋友看完履歷再投，晚上就先休息。吃完飯出去走走，沒想到走了七千多步。對了，還做了十五分鐘的肌力訓練。

**AI 自動整理的紀錄（草稿）**

| 分類 | 活動 | 進度 |
| --- | --- | --- |
| 個人成長 → 求職 | 準備應徵資料 | 已備齊，等朋友回覆，尚未投遞 |
| 運動 → 散步 | 走了七千多步 | 已完成 |
| 運動 → 肌力訓練 | 訓練 15 分鐘 | 已完成 |

寫的時候不用想該填哪一欄。助手依現有分類整理，沒提到的英語練習就留白。「七千多步」保留原本的說法，備註裡的 15 分鐘也不會計入計時統計。你確認後，有本機權限的助手可以依[紀錄指南](docs/AGENT_INTAKE_SOP.md)檢查有沒有重複、儲存活動並產生新報表。

> 訓練其實是週一的。週一我還用英語講解完一道題，幫我補記一下。

請助手先核對這兩天的紀錄。已存入的訓練用 `activity.correct` 改回週一，英語口說查不到才補記。有好幾筆都可能符合時，先問清楚。後來你說「剛投了」，再依實際投遞日記下這一步，保留週二準備資料的進度。

### 2. 晚上討論明天做什麼，早上收到提醒

**週二晚上**，你說「這週優先找工作，但履歷還在等朋友回覆」。助手可以從日記裡找出一件現在就能做的事。

> 明天先準備一個面試時能分享的專案經驗。挑一個你解決過的問題，寫下當時的困難和你的做法。履歷等朋友回覆再改。

**週三早上**，助手在你設定的時間提醒你。打開手機看板，也能看到昨晚決定的重點和行動步驟。

> 早安！今天先挑一個專案，寫下你解決了什麼問題、怎麼解決的。

這需要在支援排程的助手裡設定早晚提醒，並依[助手工作流程](docs/NOTION_WORKFLOW.md)授權發佈建議。晚間送出紀錄後，助手可以把一個重點和 1–5 個行動步驟寫進 Notion 的 Advice。晨間助手和網頁看板都依日期讀取，明天的建議不會提前取代今天的有效建議。只想在對話裡討論，也可以不發佈。

### 3. 用自己的話調整計畫和休假

> 明天下午休息，上午只有十分鐘。把專案經驗縮成兩句話。要是起床還很累，就留白。

規則隨時可以改。體力、心情和天氣由你提供，或由助手透過獲授權的工具查詢。長期清單可以另外保留「等回覆 → 改履歷 → 投遞」和「暫緩英語考試」，當天只挑眼前能做的一步。換對話時，記得帶上仍適用的規則和清單。

想把安排留在[每日計畫檔](docs/ELASTIC_PLANNING_CONTRACT.md)裡，可以按星期幾設定工作、全天休息、上午休息或下午休息。預設每天都是工作日。單日或連續日期的例外設定優先，例如把這週日的休假換到週六，或連休三天。用 `planning preview` 預覽，確認後用 `planning apply` 更新現有檔案。

### 4. 分類跟著生活一起變

> 以後把英語口說單獨記在「個人成長 → 英語」下面，跟解題練習分開。先別動以前的紀錄。

「個人成長」是模組，「英語」和「求職」是子模組，「用英語講解完一道題」是一筆活動。矩陣中，父模組本身或底下任何一層當天有一筆完成紀錄，父模組那格就可能顯示完成。想知道履歷投了沒，還是要看求職明細。

一開始只設幾個大類就夠了。如果最近常在日記裡提到攝影，週五回顧時助手可以依獲准查看的近期紀錄，建議把攝影獨立出來。新增分類和移轉舊紀錄分別由你決定。

經你確認後，有本機權限的助手可以用 `module` 指令新增、重新命名、移動模組或變更設定。每個要記活動的模組都得單獨設定活動類型，子模組不會繼承父層定義。已有的類別可依目前有效的設定記錄。[模組與指令範例](docs/CONTRACTS.md#m2-module-commands-and-queries) · [設定範例](examples/module-config.synthetic.json)

### 5. 週五用現有日記回顧，不用再寫一份週報

把[週五回顧範本](docs/NOTION_WORKFLOW.md)加到晨間任務裡。助手可以在週五早上回顧上週五到本週四的紀錄，整理成果、遇到的困難和下週重點。假設你後來補了一句「週四收到回覆，改完就投了」，助手就能串起這幾天的進度。

> **本週進度**　週二備齊資料，週四修改後投遞。
>
> **遇到的困難**　等朋友回覆期間，履歷暫時沒辦法定稿。
>
> **下週試試**　把履歷寄給朋友時，順手挑好一個面試能用的例子。

補記依實際發生日計入。沒回報的部分保留未知，資料不足時略過完成率。

### 6. 從一天的明細看到一個月的變化

**本機 HTML** 可查看近 7 天或 30 天的報表。開啟「活动节律」的七天矩陣，點週一看訓練和英語口說，點週二看散步和準備應徵資料。清除日期篩選，再選「求職」，就能找到實際投遞的那天。[查看七天矩陣範例](docs/images/dashboard-rhythm.png)

**網頁看板** 的「矩陣」可以切換 7、14、30 天。在「洞察」裡單選英語，看看最近一個月通常在星期幾練習，再比較近 7 天和近 30 天的表現，決定要不要換個練習時間。

### 7. 休假照樣能記錄，完成今日重點才會亮起

全天休息會隱藏原來的重點。想出去散步照樣能記，明天也不會自動補排。工作日和只休半天的日子最多排一個重點。

- **看模組排程。** 設定每週排程後，矩陣會區分沒有安排、排了還沒回報，以及明確說沒做的情況。
- **看今日重點。** 串接每日計畫並同步到網頁看板後，明確留白是「未排」，證據不足是「未知」，確認沒做才是「明確未做」。
- **看完成標記。** 把「寫完整經驗」改成「寫兩句話」後，請助手把你確認的完成紀錄連到當天的新版重點。活動在核准的統計範圍內、存入資料庫並同步後，網頁重點卡才會亮起並打勾。一般的求職活動、舊版回報和待匯入紀錄都不能代替它。

### 8. 用手機看進度，長期紀錄自己保管

活動存在本機 SQLite，可以離線查看產生的 HTML，也可以匯出備份。想在外面查看，依[部署指南](widget/README.md)設定唯讀網頁看板，再加入手機主畫面。

電腦暫時離線時，網頁也能顯示近期寫進 Notion Inbox 的活動，並標示哪些還在等候匯入。本機同步成功後再核對匯入狀態。你可以選擇同步哪些模組、顯示什麼別名，以及排除哪些敏感分類。傳給線上助手或寫進 Notion 的內容會離開本機。

<p align="center">
  <a href="./docs/images/demo-mobile-zh-tw.gif"><img src="./docs/images/demo-mobile-zh-tw.gif" width="252" alt="手機版的當日總覽與重點卡" /></a>
  <br />
  <sub>手機看板示範 · 虛構資料</sub>
</p>

## 手動安裝

從儲存庫根目錄開始。還沒有原始碼就先下載解壓縮，或用 Git 取得。

```sh
git clone https://github.com/LIU423/DailyTrack.git
cd DailyTrack
```

啟用獨立的 **Python 3.12** 環境後再安裝。使用 Conda 時可先執行 `conda env create -f environment.yml`，再執行 `conda activate dailytrack`。只用本機報表可以略過 Node.js 和 Notion。

```sh
python -m pip install -e .
```

<details>
<summary>試記一筆虛構的散步紀錄，產生 walk.html</summary>

在儲存庫根目錄執行 `python`，將以下整段貼到 Python 互動視窗。每次都會建立一個暫存目錄，僅供這組範例指令使用。開啟最後印出的路徑，查看 `Walking` 底下的 `Walked over 7,000 steps`。輸入 `exit()` 回到終端機。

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

### 開始寫自己的日記

```sh
python -m life_os setup
```

第一次執行會在 `~/.personal-life-os` 建立 `life-os.sqlite3` 和 `dailytrack.html`。新資料庫沒有預設模組。先告訴助手你想記的第一類活動，例如「運動 → 散步」。也可以自行用 `module create`、`module configure` 建好分類，再依[指令格式](docs/CONTRACTS.md#m3-records-and-corrections)用 `submit` 送出活動。

- **目錄和日期。** 自選目錄時，在同一個終端機為所有指令設定 `LIFE_OS_DATA_DIR`，指向儲存庫外的目錄。`setup --data-dir` 只適用於當次。報表時區預設為 `Asia/Shanghai`，可用 `LIFE_OS_TIMEZONE` 修改。
- **保存與換機。** HTML 是含明細的靜態快照。用 `python -m life_os report html ../review-01.html` 產生新檔案，每次換檔名。請勿將報表與資料庫放進 Git。換機或重新開始前，用 `exchange export` 備份，另存計畫和同步設定。完整還原前請在新目錄初始化空資料庫，再用 `exchange import` 加 `--dry-run` 預先檢查。確認還原成功前保留原目錄。[備份與還原](docs/CONTRACTS.md#m6-local-snapshot-exchange-format-1)

## 網頁看板示範

只想看看效果，在原始碼根目錄用 **Node.js 22+** 執行以下指令，無需安裝 Python 或連結帳號。

```sh
node widget/dev.js --demo
```

開啟[重點已完成](http://127.0.0.1:8787/?m12=revised_focus_complete&lang=zh-TW)或[全天休息](http://127.0.0.1:8787/?m12=range_rest_hides_prior_plan&lang=zh-TW)，從「總覽」切到「矩陣」。這裡使用另一組虛構資料，包含簡體中文範例名稱，讀不到你的 `walk.html`。如果目前使用的應用程式有瀏覽器側邊欄，也可以在那裡開啟連結。按 `Ctrl+C` 停止示範。

## 需要跨裝置時再串接 Notion

1. 依[設定指南](docs/NOTION_SETUP.md)準備私人的 Inbox、Modules 和 Daily Summary，執行 `python -m life_os setup --notion`。精靈會產生本機設定與唯讀提示詞，預設關閉實際同步。設定權杖、啟用 `live_enabled`，先用測試資料預覽匯入結果，再依[助手工作流程](docs/NOTION_WORKFLOW.md)授權寫入。
2. 助手依核准的分類對應，把去除敏感資訊的活動放進 **Inbox**。此時只是暫存。本機 `notion pull` 或 `notion sync` 匯入成功後，核對該列的「已入库」及指令 ID。Inbox 不會把整段日記或標題複製成本機備註。更正已匯入的活動請在本機修訂。
3. `notion sync` 也會發佈核准的彙總資料。依[部署指南](widget/README.md)設定 Widget State 和唯讀 PWA，查看同步後的狀態。重點卡需要設定 `planning_manifest`，透過 Inbox 確認重點時，還要升級該表並填入計畫預覽裡的重點參照。文字建議可另接 Advice。網頁可能先顯示待匯入的資料，是否更新請以實際畫面為準。手動同步驗證成功後，可選用指南中的 Windows 排程工作。

<details>
<summary>讓助手透過 Inbox 新增分類或移轉舊紀錄</summary>

預設只能按現有對應記活動。要新增模組或子模組，先授權升級 Inbox，執行 `notion upgrade-inbox` 並另行開啟 `inbox.auto_promote`，重新產生助手提示詞。確認名稱、父層和新路由後，匯入核准的 `module.promote` 會建立模組、設定活動類型並登錄路由。只新增時請留空 `migrate_source_ids`。移轉須另行確認並先備份，指定的舊活動會換 ID，原修訂版本會被移除。[詳細條件](docs/CONTRACTS.md#可选模块提升与历史回填)

</details>

## 常見問題

**一定要連 Notion 嗎？** 不需要。本機指令和 HTML 可以獨立使用。傳給線上助手或寫進 Notion 的內容會離開本機，請先移除敏感資訊。

**只有聊天助手可以嗎？** 可以先整理紀錄和討論明天的安排。存到本機需要你或獲授權的助手執行指令。

**為什麼看板上找不到？** 先用 `python -m life_os activity list` 核對同一目錄裡的紀錄和發生日期。只有草稿或待匯入資料時，先完成提交或匯入。已存入資料庫就開啟新產生的 HTML，或核對網頁同步時間和顯示範圍。重跑 `setup` 不會更新已有的報表。
