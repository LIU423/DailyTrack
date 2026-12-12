# DailyTrack

[![License: MIT](https://img.shields.io/badge/License-MIT-2d5a3c?style=flat-square)](LICENSE)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776ab?style=flat-square&logo=python&logoColor=white)
![Node.js 22+](https://img.shields.io/badge/Node.js-22%2B-339933?style=flat-square&logo=node.js&logoColor=white)
![Storage: Local-first SQLite](https://img.shields.io/badge/Storage-Local--first%20SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)
![PWA: Zero-dep · 4 Locales](https://img.shields.io/badge/PWA-Zero--dep%20%C2%B7%204%20Locales-2d5a3c?style=flat-square)

[English](README.md) | [简体中文](README.zh-CN.md) | **繁體中文** | [日本語](README.ja.md)

DailyTrack 讓你像平常一樣寫日記。跟 AI 助手說說今天做了什麼，它會整理你想留下的紀錄，再給你一個明天可以做的建議。你可以請它參考最近的目標、當天的精神、心情，甚至天氣。

## 快速開始

把下面這段發給 **Dot**，或你平常用的 **Codex、Claude Code、Antigravity**。請助手從適合你的最簡單用法開始。

```text
我想開始用 DailyTrack。請先看 https://github.com/LIU423/DailyTrack ，帶我用最簡單的方式寫一則日常紀錄，並取得一個明天的建議。先問我想記錄什麼、給建議時要考慮什麼。先用一個例子走一遍，再視需要加入其他功能。如果你能操作本機，可以幫我設定；連接帳號或同步我的資料前先問我。
```

只能聊天的助手也能帶你試一次。安裝可交給能使用本機終端機的助手，或參考下方的手動設定。

<table>
  <tr>
    <td width="70%" valign="top">
      <img src="docs/images/demo-desktop-zh-tw.gif" alt="DailyTrack 桌面端網頁看板示範（合成範例資料）" />
      <br />
      <sub>桌面端網頁視圖：總覽、30 日走勢、矩陣與日詳情、洞察，以及彈性計畫重點／休息日與深淺色切換</sub>
    </td>
    <td width="30%" valign="top">
      <img src="docs/images/demo-mobile-zh-tw.gif" alt="DailyTrack 手機端獨立 PWA 示範（合成範例資料）" />
      <br />
      <sub>手機端獨立 PWA：四欄底部導覽、當日重點卡片與深淺色切換</sub>
    </td>
  </tr>
</table>

<details>
<summary>查看純本機離線 HTML 看板截圖（無需 Node.js 或任何雲端服務）</summary>

![DailyTrack 本機離線 HTML 看板桌面端（合成範例資料）](docs/images/dashboard-desktop.png)

<table>
  <tr>
    <td width="66%" valign="top">
      <img src="docs/images/dashboard-rhythm.png" alt="本機離線 HTML 看板最近 7 天活動節律矩陣與模組列表（合成資料）" />
      <br />
      <sub>單檔離線 HTML 看板：支援 7/30 日切換、時長柱狀圖／活動節律矩陣與子樹篩選</sub>
    </td>
    <td width="34%" valign="top">
      <img src="docs/images/dashboard-mobile.png" alt="本機離線 HTML 看板行動端窄螢幕視圖（合成資料）" />
      <br />
      <sub>窄螢幕與手機離線檢視，零外部網路請求</sub>
    </td>
  </tr>
</table>

</details>

## 一天怎麼用

晚上像平常說話一樣寫幾句，例如：

> 今天走了 25 分鐘，作品集頁面寫了一半。明天可能下雨，我也有點累，幫我挑一件能做的事。

助手會先讓你看它準備記什麼，確認後再送出。紀錄儲存後可以在看板回顧；若啟用了建議流程，明天的建議會與今天的紀錄分開。你可以只排一件重點，也可以改計畫或休息。沒安排與休息都不算未完成。

### 想記錄哪些事

**模組**是想長期記錄的一類事，例如「運動」；**子模組**是選用的細分，例如「步行」或「肌力訓練」；**活動**是實際發生的事，例如「走了 25 分鐘」。開始用幾個大類就好，之後可以請助手建議怎麼細分。啟用[模組晉升](docs/NOTION_SETUP.md)後，AI 也能依已設定的流程協助建立你確認的子模組，不會擅自開啟同步路由或搬動舊紀錄。

可以只在本機使用，需要時再加 Notion 同步與手機看板。下方的設定指南包含這兩種用法。

<details>
<summary>資料如何流動</summary>

```mermaid
flowchart LR
    B["ChatGPT / Notion MCP\n（自然語言回執與建議）"] -->|"寫入待入庫 / 建議"| C["Notion 無頭中轉層\n(Inbox / Modules / Summary / Advice / Widget State)"]
    C -->|"本機定時 notion sync\n（驗證去重後落庫）"| D["本機 SQLite\n（唯一事實來源）"]
    D -->|"白名單去識別投影\n+ 30 日狀態快照"| C
    C -->|"唯讀拉取去識別資料"| F["手機與桌面獨立 PWA\n(Cloudflare Workers / Vercel)"]
    A["命令列 / 本機 AI 助手\n（純本機直連入口）"] -->|"submit"| D
    D -->|"report html"| E["單檔離線 HTML 看板"]
```

</details>

## 先試合成示範

想先點開看板看看效果再決定是否部署？只需 **Node.js 22+**，無需安裝 Python、無需 Notion 帳號或權杖，也不會連線任何個人資料庫：

```sh
node widget/dev.js --demo
```

開啟 [本機示範看板](http://127.0.0.1:8787/?lang=zh-TW) 即可瀏覽「總覽 / 矩陣 / 洞察 / 日誌」四個視圖，並切換深淺色與四語（如需載入自託管字體，可先執行一次 `node widget/scripts/prepare-fonts.mjs`；註：介面已完整支援四語，`widget/core.js` 內建的範例條目為簡體中文，上方動圖為對應語系的合成預覽）。

想看彈性計畫在看板上的呈現，可直接開啟兩個合成情境，並在「總覽」與「矩陣」之間切換：

- [當日重點已完成](http://127.0.0.1:8787/?m12=revised_focus_complete&lang=zh-TW)
- [全天休息](http://127.0.0.1:8787/?m12=range_rest_hides_prior_plan&lang=zh-TW)（全天休息不計為失敗，仍可檢視主動紀錄）

## 手動從零搭建

想自己一步步配好，或者只用到其中一部分功能，可以按下面 4 步順序操作。**第 1 步做完就能在本機紀錄和查看離線看板**；第 2–4 步再依序接上 ChatGPT 回執、自動同步和手機看板。

| 使用方式 | 所需環境 | 平時怎麼記 | 怎麼看看板 | 資料是否離開本機 |
| --- | --- | --- | --- | --- |
| **完整日常閉環（第 1–4 步）** | Python 3.12 + 私有 Notion + ChatGPT + Cloudflare Workers / Vercel | ChatGPT 自然語言回執 → Notion Inbox → 本機 `notion sync` | 手機與桌面獨立 PWA + 本機離線 HTML | 僅出站去識別白名單與選用 `Advice` |
| **本機 + 彈性計畫** | Python 3.12 | v1 JSON 清單 + 已確認活動回執 | 本機 `planning preview`（啟用 Notion／PWA 時可同步） | 預設否 |
| **純本機離線（僅第 1 步）** | Python 3.12 | 命令列或本機 AI 助手 | 單檔離線 HTML / 終端彙整 | 否，完全離線 |

### 1. 安裝並開啟本機看板

複製正式儲存庫 `LIU423/DailyTrack`，建立並啟用 **Python 3.12**（`>=3.12, <3.13`）隔離環境（使用 Conda 可直接執行 `conda env create -f environment.yml && conda activate dailytrack`，也可用自己的虛擬環境），接著在儲存庫根目錄執行：

```sh
python -m pip install -e .
python -m life_os setup
```

執行後會印出 `dailytrack.html` 的路徑，點開就能看到你的本機離線看板。SQLite 資料庫（`life-os.sqlite3`）和報告預設放在儲存庫之外的 `~/.personal-life-os`（可用 `--data-dir <目錄>` 與 `--timezone <IANA時區>` 自訂，程式不會把個人資料建在 Git 儲存庫內）。

> 只想純本機使用？做到這裡就可以直接開始——依 [日常回執入庫指南](docs/AGENT_INTAKE_SOP.md)（簡體中文）讓本機 AI 助手幫你錄入，或直接使用命令列（`life-os module`、`life-os submit`、`life-os analytics report`、`life-os report html`；規格見 [docs/CONTRACTS.md](docs/CONTRACTS.md)）。

### 2. 接入 ChatGPT 和 Notion

先在自己的 Notion 私有空間按指南建好並授權 `Inbox`、`Modules` 與 `Daily Summary` 三張表，再執行精靈產生本機設定（預設關閉自動同步、不索取權杖）與提示詞模板：

```sh
python -m life_os setup --notion
```

接著按指南把產生的專案入口和晚間回執模板裝到 ChatGPT，並跑一次唯讀同步預演，確認設定無誤後再進入下一步。[Notion 設定指南](docs/NOTION_SETUP.md)（簡體中文） · [ChatGPT 工作流](docs/NOTION_WORKFLOW.md)（簡體中文）

### 3. 先用測試資料試通一次，再開啟定時同步

正式啟用自動同步前，先用隔離測試資料走一遍完整閉環：送一筆測試回執 → 確認它進入 Notion `Inbox` → 手動跑一次同步，看它寫入本機 SQLite → 再重跑一次同步，確認不會重複記兩筆。確認通過後，再按指南設定本機定時同步。[同步與排程工作](docs/NOTION_SETUP.md)（簡體中文）

### 4. 在手機上看當天重點和歷史變化

依契約配好日計畫清單（可先用合成範例在本機預覽：`python -m life_os --json planning preview --plan examples/elastic-planning.synthetic.json --date 2025-07-03 --as-of 2025-07-03T19:00:00+08:00`）、Notion `Advice` 與 `Widget State`，再把零相依唯讀 PWA（`widget/`）部署到 Cloudflare Workers 或 Vercel。在手機瀏覽器開啟一次解鎖連結（寫入 `HttpOnly; Secure` Cookie 後會自動跳回乾淨 `/` 網址，不把金鑰留在網址列）並加入主畫面，用測試資料確認手機上能看到當天重點、休息安排與活動紀錄。[彈性計畫設定](docs/ELASTIC_PLANNING_CONTRACT.md)（簡體中文） · [PWA 部署與安裝](widget/README.md)（英文）

## 備份與隱私邊界

- **本機 SQLite 是唯一事實來源**：斷網、停用 Notion 或不部署 PWA 都不影響本機紀錄、統計與離線 HTML 看板。可用 `life-os exchange export <路徑>.jsonl` 匯出附 SHA-256 校驗的 UTF-8 JSONL 單檔備份，並以 `life-os exchange import <路徑>.jsonl --dry-run` 預檢還原（不會執行輸入內的設定或 SQL）。
- **選用雲端出站白名單**：啟用 Notion／PWA 同步時，只同步核准模組的顯示別名、狀態、7/30 日彙整、去識別 30 日狀態編碼與核准重點短標題；預設不上傳自由文字備註、原始活動標題、敏感分支與敏感歷史、本機模組 UUID 或完整個人資料庫。選用的 ChatGPT `Advice` 僅停留在展示層，絕不寫回 SQLite。
- **個人資料不進 Git**：個人資料庫、備份、本機設定、產生的提示詞、離線報告與 `NOTION_TOKEN` 均放在儲存庫之外。本儲存庫內的截圖、動圖、範例設定與示範資料皆為合成範例。

## 文件索引

| 文件 | 內容 |
| --- | --- |
| [docs/NOTION_SETUP.md](docs/NOTION_SETUP.md)（簡體中文） | Notion 資料來源準備、本機設定、同步預演與 Windows 靜默排程設定 |
| [docs/NOTION_WORKFLOW.md](docs/NOTION_WORKFLOW.md)（簡體中文） | ChatGPT / Notion MCP 工作流模板、寫入邊界與驗收清單 |
| [widget/README.md](widget/README.md)（英文） | 獨立 PWA 應用的本機預覽、環境變數、Cloudflare Workers / Vercel 部署與主畫面安裝 |
| [docs/ELASTIC_PLANNING_CONTRACT.md](docs/ELASTIC_PLANNING_CONTRACT.md)（簡體中文） | 彈性計畫 v1 清單、休息日／半日休語意、重點回執驗證與同步契約 |
| [docs/AGENT_INTAKE_SOP.md](docs/AGENT_INTAKE_SOP.md)（簡體中文） | 本機 AI 助手將日常文字回執去識別存檔、入庫並更新離線看板的操作指南 |
| [docs/CONTRACTS.md](docs/CONTRACTS.md)（簡體中文／英文） | 命令信封、模組與紀錄協議、統計口徑、Notion 三表契約與擴充邊界 |

[MIT License](LICENSE)
