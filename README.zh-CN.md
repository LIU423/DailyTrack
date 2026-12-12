# DailyTrack

[![License: MIT](https://img.shields.io/badge/License-MIT-2d5a3c?style=flat-square)](LICENSE)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776ab?style=flat-square&logo=python&logoColor=white)
![Node.js 22+](https://img.shields.io/badge/Node.js-22%2B-339933?style=flat-square&logo=node.js&logoColor=white)
![Storage: Local-first SQLite](https://img.shields.io/badge/Storage-Local--first%20SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)
![PWA: Zero-dep · 4 Locales](https://img.shields.io/badge/PWA-Zero--dep%20%C2%B7%204%20Locales-2d5a3c?style=flat-square)

[English](README.md) | **简体中文** | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md)

DailyTrack 让你像平时一样写日记。跟 AI 助手说说今天做了什么，它帮你整理想留下的记录，再给你一个明天可以做的建议。你可以让它参考最近的目标、当天的精力、心情，甚至天气。

## 快速开始

把下面这段发给 **Dot**，或者你常用的 **Codex、Claude Code、Antigravity**。让助手按你的需求带你起步。

```text
我想开始用 DailyTrack。请先看 https://github.com/LIU423/DailyTrack ，带我用最简单的方式写一条日常记录，并拿到一条明天的建议。问我想记录什么、给建议时要考虑什么。先用一条例子走一遍，再按需加其他功能。如果你能操作本机，可以帮我搭好；连接账号或同步我的数据前先问我。
```

只能聊天的助手也能带你走一遍。安装可以交给能用本机终端的助手，或看下方的手动搭建。

<table>
  <tr>
    <td width="70%" valign="top">
      <img src="docs/images/demo-desktop-zh-cn.gif" alt="DailyTrack 桌面端网页看板演示（合成示例数据）" />
      <br />
      <sub>桌面端网页视图：概览、30 日走势、矩阵与日详情、洞察，以及弹性计划重点/休息日与深浅色切换</sub>
    </td>
    <td width="30%" valign="top">
      <img src="docs/images/demo-mobile-zh-cn.gif" alt="DailyTrack 手机端独立 PWA 演示（合成示例数据）" />
      <br />
      <sub>手机端独立 PWA：四栏底部导航、当日重点卡片与深浅色切换</sub>
    </td>
  </tr>
</table>

<details>
<summary>查看纯本地离线 HTML 看板截图（无需 Node.js 或任何云服务）</summary>

![DailyTrack 本地离线 HTML 看板桌面端（合成示例数据）](docs/images/dashboard-desktop.png)

<table>
  <tr>
    <td width="66%" valign="top">
      <img src="docs/images/dashboard-rhythm.png" alt="本地离线 HTML 看板最近 7 天活动节律矩阵与模块列表（合成数据）" />
      <br />
      <sub>单文件离线 HTML 看板：支持 7/30 日切换、时长柱状图 / 活动节律矩阵与子树筛选</sub>
    </td>
    <td width="34%" valign="top">
      <img src="docs/images/dashboard-mobile.png" alt="本地离线 HTML 看板移动端窄屏视图（合成数据）" />
      <br />
      <sub>窄屏与移动端离线查看，零外部网络请求</sub>
    </td>
  </tr>
</table>

</details>

## 一天怎么用

晚上用平常说话的方式写几句，例如：

> 今天走了 25 分钟，作品集页面写了一半。明天可能下雨，我也有点累，帮我挑一件能做的事。

助手先让你看它准备记什么，确认后再提交。记录保存后可以在看板回看；如果启用了建议流程，明天的建议和今天的记录是分开的。你可以只排一件重点，也可以改计划或休息。没安排和休息都不算没完成。

### 想记录哪些事

**模块**是想长期记录的一类事，比如「运动」；**子模块**是可选的细分，比如「步行」或「力量训练」；**活动**是实际发生的事，比如「走了 25 分钟」。先用几个大类就够了，日后可以让助手帮你建议怎么拆。启用[模块晋升](docs/NOTION_SETUP.md)后，AI 也能按已配置的流程帮你创建确认过的子模块，不会擅自开同步路由或搬旧记录。

可以只在本机使用；需要时再加 Notion 同步和手机看板。下方的搭建指南覆盖这两种用法。

<details>
<summary>数据怎么流转</summary>

```mermaid
flowchart LR
    B["ChatGPT / Notion MCP\n（自然语言回执与建议）"] -->|"写入待入库 / 建议"| C["Notion 无头中转层\n(Inbox / Modules / Summary / Advice / Widget State)"]
    C -->|"本机定时 notion sync\n（校验去重后落库）"| D["本地 SQLite\n（唯一事实来源）"]
    D -->|"白名单脱敏投影\n+ 30 日状态快照"| C
    C -->|"只读拉取脱敏数据"| F["手机与桌面独立 PWA\n(Cloudflare Workers / Vercel)"]
    A["命令行 / 本地 AI 助手\n（纯本地直连入口）"] -->|"submit"| D
    D -->|"report html"| E["单文件离线 HTML 看板"]
```

</details>

## 先试合成演示

想先点开看板看看效果再决定是否部署？只需 **Node.js 22+**，无需安装 Python、无需 Notion 账号或令牌，也不会连接任何个人数据库：

```sh
node widget/dev.js --demo
```

打开 [本地演示看板](http://127.0.0.1:8787/) 即可浏览「概览 / 矩阵 / 洞察 / 日志」四个视图，并切换深浅色与四语（如需与线上一致的自托管字体，可先执行一次 `node widget/scripts/prepare-fonts.mjs`）。

想看弹性计划在看板上的表现，可以直接打开两个合成场景，并在「概览」和「矩阵」之间切换：

- [当日重点已完成](http://127.0.0.1:8787/?m12=revised_focus_complete)
- [全天休息](http://127.0.0.1:8787/?m12=range_rest_hides_prior_plan)（全天休息不把当天算成失败，仍可查看主动记录）

## 手动从零搭建

想自己一步步配好，或者只用到其中一部分功能，可以按下面 4 步顺序操作。**第 1 步做完就能在本机记录和查看离线看板**；第 2–4 步再依次接上 ChatGPT 回执、自动同步和手机看板。

| 使用方式 | 所需环境 | 平时怎么记 | 怎么看看板 | 数据是否离开本机 |
| --- | --- | --- | --- | --- |
| **完整日常闭环（第 1–4 步）** | Python 3.12 + 私有 Notion + ChatGPT + Cloudflare Workers / Vercel | ChatGPT 自然语言回执 → Notion Inbox → 本机 `notion sync` | 手机与桌面独立 PWA + 本地离线 HTML | 仅出站脱敏白名单与可选 `Advice` |
| **本地 + 弹性计划** | Python 3.12 | v1 JSON 清单 + 已确认活动回执 | 本地 `planning preview`（启用 Notion/PWA 时可同步） | 默认否 |
| **纯本地离线（仅第 1 步）** | Python 3.12 | 命令行或本地 AI 助手 | 单文件离线 HTML / 终端汇总 | 否，完全离线 |

### 1. 安装并打开本地看板

克隆正式仓库 `LIU423/DailyTrack`，创建并激活 **Python 3.12**（`>=3.12, <3.13`）隔离环境（用 Conda 可直接运行 `conda env create -f environment.yml && conda activate dailytrack`，也可以用自己的虚拟环境），然后在仓库根目录执行：

```sh
python -m pip install -e .
python -m life_os setup
```

执行后会打印出 `dailytrack.html` 的路径，双击打开就能看到你的本地离线看板。SQLite 数据库（`life-os.sqlite3`）和报告默认放在仓库之外的 `~/.personal-life-os`（可用 `--data-dir <目录>` 和 `--timezone <IANA时区>` 自定义，程序不会把个人数据建在 Git 仓库里）。

> 只想纯本地使用？做到这里就可以直接开始——按 [日常回执入库指南](docs/AGENT_INTAKE_SOP.md) 让本地 AI 助手帮你录入，或直接用命令行（`life-os module`、`life-os submit`、`life-os analytics report`、`life-os report html`；协议见 [docs/CONTRACTS.md](docs/CONTRACTS.md)）。

### 2. 接入 ChatGPT 和 Notion

先在自己的 Notion 私有空间按指南建好并授权 `Inbox`、`Modules` 和 `Daily Summary` 三张表，再运行向导生成本地配置（默认关闭自动同步、不索取令牌）和提示词模板：

```sh
python -m life_os setup --notion
```

接着按指南把生成的项目入口和晚间回执模板装到 ChatGPT，并跑一次只读同步预演，确认配置无误后再进入下一步。[Notion 配置指南](docs/NOTION_SETUP.md) · [ChatGPT 工作流](docs/NOTION_WORKFLOW.md)

### 3. 先用测试数据试通一次，再开启定时同步

正式启用自动同步前，先用隔离测试数据走一遍完整闭环：发一条测试回执 → 确认它进入 Notion `Inbox` → 手动跑一次同步，看它落进本地 SQLite → 再重跑一次同步，确认不会重复记两遍。确认通过后，再按指南配置本机定时同步。[同步与计划任务](docs/NOTION_SETUP.md)

### 4. 在手机上看当天重点和历史变化

按契约配好日计划清单（可以先用合成样例本地预览：`python -m life_os --json planning preview --plan examples/elastic-planning.synthetic.json --date 2025-07-03 --as-of 2025-07-03T19:00:00+08:00`）、Notion `Advice` 和 `Widget State`，再把零依赖只读 PWA（`widget/`）部署到 Cloudflare Workers 或 Vercel。在手机浏览器打开一次解锁链接（写入 `HttpOnly; Secure` Cookie 后会自动跳回干净 `/` 地址，不把密钥留在地址栏）并添加到主屏幕，用测试数据确认手机上能看到当天重点、休息安排和活动记录。[弹性计划配置](docs/ELASTIC_PLANNING_CONTRACT.md) · [PWA 部署与安装](widget/README.md)

## 数据备份与隐私边界

- **本地 SQLite 是唯一事实来源**：断开网络、停用 Notion 或不部署 PWA 都不影响本地记录、统计与离线 HTML 看板。可用 `life-os exchange export <路径>.jsonl` 导出带 SHA-256 校验的 UTF-8 JSONL 单文件备份，并用 `life-os exchange import <路径>.jsonl --dry-run` 预检恢复（不执行输入中的配置或 SQL）。
- **可选云端外传白名单**：开启 Notion / PWA 同步时，只同步获批模块的显示别名、状态、7/30 日汇总、脱敏 30 日状态编码与获批重点短标题；默认不上传自由文本备注、原始活动标题、敏感分支及敏感历史、本地模块 UUID 或完整个人库。可选的 ChatGPT `Advice` 仅停留在展示层，绝不写回 SQLite。
- **个人数据不进 Git**：个人数据库、备份、本地配置、生成的提示词、离线报告与 `NOTION_TOKEN` 均放在仓库之外。本仓库内的截图、动图、样例配置与演示数据全部为合成示例。

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [docs/NOTION_SETUP.md](docs/NOTION_SETUP.md) | Notion 数据源准备、本地配置、同步预演与 Windows 静默计划任务设置 |
| [docs/NOTION_WORKFLOW.md](docs/NOTION_WORKFLOW.md) | ChatGPT / Notion MCP 工作流模板、写入边界与验收清单 |
| [widget/README.md](widget/README.md) | 独立 PWA 应用的本地预览、环境变量、Cloudflare Workers / Vercel 部署与主屏安装 |
| [docs/ELASTIC_PLANNING_CONTRACT.md](docs/ELASTIC_PLANNING_CONTRACT.md) | 弹性计划 v1 清单、休息日/半日休语义、重点回执验证与同步契约 |
| [docs/AGENT_INTAKE_SOP.md](docs/AGENT_INTAKE_SOP.md) | 本地 AI 助手将日常文字回执脱敏存档、入库并刷新离线看板的操作指南 |
| [docs/CONTRACTS.md](docs/CONTRACTS.md) | 命令信封、模块与记录协议、统计口径、Notion 三表契约与扩展边界 |

[MIT License](LICENSE)
