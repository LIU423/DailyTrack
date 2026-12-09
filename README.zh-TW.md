# DailyTrack

[![License: MIT](https://img.shields.io/badge/License-MIT-2d5a3c?style=flat-square)](LICENSE)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776ab?style=flat-square&logo=python&logoColor=white)
![Node.js 22+](https://img.shields.io/badge/Node.js-22%2B-339933?style=flat-square&logo=node.js&logoColor=white)
![Storage: Local-first SQLite](https://img.shields.io/badge/Storage-Local--first%20SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)
![PWA: Zero-dep · 4 Locales](https://img.shields.io/badge/PWA-Zero--dep%20%C2%B7%204%20Locales-2d5a3c?style=flat-square)

[English](README.md) | [简体中文](README.zh-CN.md) | **繁體中文** | [日本語](README.ja.md)

我想保留每天那幾句回執，又不想為了記一件小事去填一張表。DailyTrack 把 ChatGPT 自然語言回執、私有 Notion 無頭中轉層、本機 SQLite 事實庫與手機／桌面獨立 PWA 串成一套日常閉環——未排程、休息日、無回饋、部分完成與明確未做分開呈現，不會把空白日或休息日算成失敗；同時也隨時支援 100% 純本機離線運行。

[一天怎麼用](#一天怎麼用) · [讓 Dot 或本機 AI 助手從零搭好（推薦）](#讓-dot-或本機-ai-助手從零搭好推薦) · [先試合成示範](#先試合成示範) · [手動從零搭建](#手動從零搭建) · [備份與隱私邊界](#備份與隱私邊界) · [文件索引](#文件索引)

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

早上看當天安排和重點，晚上在 ChatGPT 裡像聊天一樣交幾句自然語言回執：

> 今天英語聽了 25 分鐘 Podcast，完成了；訓練只暖身了一半；今日重點「發布一頁範例簡介」已提交；其餘今天沒安排。

回執會先進入你的私有 Notion `Inbox` 暫存；本機定時驗證、去重並寫入唯一事實來源 SQLite，再把核准模組的去識別摘要與 30 日狀態快照回寫到 Notion。隔天一早（以及全天隨時），手機和桌面的獨立 PWA 會顯示當前重點、活動紀錄和近 30 天的變化。

- **換了重點不遺失歷史**：當天調整重點時，舊回執仍保留在原日期與原計畫修訂下；只有與當前修訂匹配的已確認活動才會點亮重點，不把寫下的計畫算成完成。
- **不製造打卡焦慮**：休息日、未排程、無回饋（`unknown`）、部分完成（`partial`）與明確未做（`incomplete`）彼此獨立，隔日單獨取計畫，不會自動滾雪球補課。
- **本機 SQLite 始終是唯一真源**：Notion 只作無頭中轉，ChatGPT 的行動建議停留在展示層，絕不寫回本機 SQLite。

```mermaid
flowchart LR
    B["ChatGPT / Notion MCP\n（自然語言回執與建議）"] -->|"寫入待入庫 / 建議"| C["Notion 無頭中轉層\n(Inbox / Modules / Summary / Advice / Widget State)"]
    C -->|"本機定時 notion sync\n（驗證去重後落庫）"| D["本機 SQLite\n（唯一事實來源）"]
    D -->|"白名單去識別投影\n+ 30 日狀態快照"| C
    C -->|"唯讀拉取去識別資料"| F["手機與桌面獨立 PWA\n(Cloudflare Workers / Vercel)"]
    A["命令列 / 本機 AI 助手\n（純本機直連入口）"] -->|"submit"| D
    D -->|"report html"| E["單檔離線 HTML 看板"]
```

## 讓 Dot 或本機 AI 助手從零搭好（推薦）

最省事的方式是交給 **ChatGPT App 中的 Dot**（或你常用的 **Codex**、**Claude Code**、**Antigravity** 等具備本機終端機與檔案權限的 AI 助手）。直接把下面這段提示詞傳給它，它會依照正式儲存庫文件一步步幫你檢查環境、搭好本機與 Notion／PWA 整條流程，並用合成回執驗收：

```text
請幫我搭好 DailyTrack 的完整日常工作流：早上看當天重點和休息安排，晚上在 ChatGPT 裡用自然語言提交回執，Notion Inbox 暫存回執，本機定時驗證並寫入 SQLite，手機和桌面的 PWA 顯示當天情況和歷史紀錄。

使用正式儲存庫 https://github.com/LIU423/DailyTrack，以目前 README 與配套文件為準。

1. 檢查並安裝。先檢查本機的 Git、Python 3.12，以及是否已有正式儲存庫、資料目錄、Notion 設定、同步排程或 PWA。如果是全新環境，從複製儲存庫、準備 Python 隔離環境、安裝 DailyTrack 與初始化本機 SQLite 開始。如果已有安裝，核對後接續，保留既有紀錄、設定與任務。

2. 設定紀錄與計畫。依專案文件設定私有 Notion 的 Inbox、Modules、Daily Summary、Advice 與 Widget State，產生專案入口、晨間行動、晚間回執、週五復盤與彈性計畫模板。需要我決定的時區、模組、固定休息日與紀錄範圍，請集中問我。

3. 接通同步與看板。先預演本機同步並檢查同步範圍，再設定目前平台支援的定時同步，接入或部署唯讀 PWA。本機可安全完成的步驟請直接完成。遇到登入、Notion 授權、金鑰設定、啟用定時任務或雲端部署時，把需要我參與的操作集中告訴我。

4. 驗收整條流程。在隔離測試設定中，用一筆合成回執驗證 ChatGPT 提交、Notion 暫存、本機 SQLite 入庫、重跑去重、Widget State 更新與 PWA 實際顯示。再驗證一次當天重點或休息安排能正確顯示。

最後告訴我每天在哪裡提交回執、早上在哪裡看重點、手機如何開啟看板，以及自動同步何時執行。列出仍待我操作或尚未驗證的環節。
```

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
