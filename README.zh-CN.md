<div align="center">
  <img src="./src/life_os/_notion_icon.png" alt="DailyTrack" width="64" height="64" />
  <h1>DailyTrack · 照常写日记，AI 自动帮你整理</h1>
  <p><strong>把日记发给 Dot 或常用的 AI 助手。它会按你的分类整理今天的记录，再结合你的目标建议明天做什么。</strong><br />设置好提醒和同步后，第二天早上，助手会提醒你昨晚定下的重点，手机看板上也能看到。</p>
  <p><a href="./README.md">English</a> · <strong>简体中文</strong> · <a href="./README.zh-TW.md">繁體中文</a> · <a href="./README.ja.md">日本語</a></p>
  <p>
    <a href="#手动安装"><img src="https://img.shields.io/badge/Python-3.12-1b4332?style=flat-square" alt="Python 3.12" height="20" /></a>
    <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-475569?style=flat-square" alt="MIT License" height="20" /></a>
  </p>
</div>

<p align="center"><a href="#先试一条记录">发给助手的第一句话</a> · <a href="#详细功能">详细功能</a> · <a href="#手动安装">手动安装</a> · <a href="#网页看板演示">网页看板演示</a></p>

<p align="center">
  <a href="./docs/images/demo-desktop-zh-cn.gif"><img src="./docs/images/demo-desktop-zh-cn.gif" width="800" alt="桌面端查看近期走势、活动矩阵和每日明细" /></a>
  <br />
  <sub>网页看板演示 · 用虚构数据查看每日建议、活动记录和近期变化</sub>
</p>

## 先试一条记录

把下面这段发给 **Dot 或你常用的 AI 助手**，先用一小段虚构日记试试。

```text
请按 https://github.com/LIU423/DailyTrack 的当前简体中文 README 带我试用。
这是我的模拟日记。「今天终于备齐了申请材料，等朋友看完简历再投。晚饭后散步走了七千多步。」
请按类别、活动和进展整理成记录，给我看草稿，再建议明天先做什么。
如果能用本机终端，征得我同意后，按「手动安装」的临时示例只写入散步这一条，打开 walk.html。
否则给我操作步骤。请说明实际完成了哪一步。不要连接账号或使用我的日常数据库。
```

你也可以[手动运行示例](#手动安装)。打开 `walk.html`，在「近期记录与时间流」里找到 `Walking` 和散步备注。

## 详细功能

### 1. 照常写日记，AI 自动整理成结构化记录

**你在周二晚上写下的日记**

> 今天总算把申请材料凑齐了。想等朋友看完简历再投，晚上就没继续折腾。吃完饭出去走了走，一看居然有七千多步。对了，还做了十五分钟力量训练。

**AI 自动整理的记录（草稿）**

| 分类 | 活动 | 进展 |
| --- | --- | --- |
| 个人发展 → 求职 | 准备申请材料 | 已备齐，等朋友反馈，尚未投递 |
| 运动 → 散步 | 走了七千多步 | 已完成 |
| 运动 → 力量训练 | 训练 15 分钟 | 已完成 |

写的时候不用想该填哪一栏。助手按已有分类整理，没提到的英语练习就留空。「七千多步」保留原话，备注里的 15 分钟也不会算作计时记录。你确认后，有本机权限的助手可以按[记录指南](docs/AGENT_INTAKE_SOP.md)查重、提交并生成新报告。

> 训练其实是周一的。周一还用英语讲完了一道题，帮我补上。

请助手先核对这两天的记录。已经入库的训练用 `activity.correct` 改回周一，英语口述查不到才补记。有多条可能匹配时先问清楚。后来你说「刚投了」，再按实际投递日记下这一步，保留周二准备材料的进展。

### 2. 晚上商量明天做什么，早上收到提醒

**周二晚上**，你说「这周求职优先，但简历还在等反馈」。助手可以从日记里找出一件现在就能做的事。

> 明天先准备一个面试能用的项目事例。挑一个你解决过的问题，写下当时的困难和你的做法。简历等朋友回复再改。

**周三早上**，手机看板上能看到昨晚定下的重点和行动步骤。助手按你设定的时间发来提醒。

> 早上好！今天先挑一个项目，写下你解决了什么问题、怎么解决的。

这需要在支持定时任务的助手里设置早晚提醒，并按[助手工作流](docs/NOTION_WORKFLOW.md)授权发布建议。晚间提交后，助手可以把一个重点和 1–5 条行动写入 Notion 的 Advice。晨间助手和网页看板都按日期读取，明天的建议不会提前替换今天的有效建议。只想在聊天里讨论，也可以不发布。

### 3. 用自己的话调整计划和休息日

> 明天下午休息，上午只有十分钟。把项目事例缩成两句话。要是起床还很累，就留空。

你可以随时改规则。精力、心情和天气由你提供，或由助手通过获准的工具查询。长期清单可以另存「等反馈 → 改简历 → 投递」和「暂缓英语考试」，当天只选能推进的一步。换对话时，记得带上仍适用的规则和清单。

想把安排留在[日计划文件](docs/ELASTIC_PLANNING_CONTRACT.md)里，可以按星期几设置工作、全天休息、上午休息或下午休息。默认每天都是工作日。单日或连续日期的例外可以覆盖每周安排，例如把本周日的休息换到周六，或连休三天。用 `planning preview` 预览，确认后用 `planning apply` 更新已有文件。

### 4. 分类跟着生活一起变

> 以后把英语口述单独记在「个人发展 → 英语」下面，不用再归到刷题。先别动以前的记录。

「个人发展」是模块，「英语」和「求职」是子模块，「用英语讲完一道题」是一条活动。矩阵里，只要「个人发展」或它下面任一分类当天有一条完成记录，父模块那一格就会显示完成。要知道申请有没有投，仍要看求职明细。

一开始只设几个大类就够了。如果最近常在日记里提到摄影，周五复盘时助手可以根据获准查看的近期记录，建议把摄影单列。新建分类和迁移旧记录分别由你决定。

经你确认，有本机权限的助手可以用 `module` 命令新建、改名、移动模块或修改配置。每个用来记活动的模块都要单独配置活动类型，子模块不继承父级定义。已有类别可以直接按有效配置记录。[模块与命令示例](docs/CONTRACTS.md#m2-module-commands-and-queries) · [示例配置](examples/module-config.synthetic.json)

### 5. 周五用已有日记复盘，不用再写一份周报

把[周五复盘模板](docs/NOTION_WORKFLOW.md)附到晨间任务里。助手可以在周五早上回顾上周五到本周四的记录，梳理成果、卡点和下周重点。比如这周你后来补充了「周四收到反馈，改完就投了」，复盘就能串起这几天的进展。

> **本周进展**　周二备齐材料，周四修改后投递。
>
> **主要卡点**　简历要等反馈才能定稿。
>
> **下周试试**　发出简历请人审阅时，顺手挑好一个面试事例。

补记按实际发生日计入。没反馈的地方保留未知，记录不足时省略完成率。

### 6. 从一天的明细看到一个月的变化

**本地 HTML** 可以看近 7 天或 30 天的报告。打开「活动节律」里的七天矩阵，点周一看训练和英语口述，点周二看散步和材料准备。清除日期筛选，再选「求职」，就能找到实际投递的那天。[查看七天矩阵示例](docs/images/dashboard-rhythm.png)

**网页看板** 的「矩阵」可切换 7、14、30 天。在「洞察」里单选英语，看看最近一个月通常在星期几练习，再对照近 7 天和近 30 天的表现，决定要不要换个练习时间。

### 7. 休息照样能记录，完成今日重点才会亮起

全天休息会隐藏原重点。想出去散步照样能记，明天也不会自动补课。工作日和只休半天的日子最多排一个重点。

- **看模块排期。** 设置每周排期后，矩阵会区分没有安排、已排待反馈和明确没做。
- **看今日重点。** 接入日计划并同步到网页看板后，明确留空是「未排」，证据不足是「未知」，确认没做才是「明确未做」。
- **看完成标记。** 把「写完整事例」改成「写两句话」后，请助手把确认完成的记录关联到当天新版重点。这条活动在你允许同步的范围内，成功入库并同步后，网页重点卡才会高亮打勾。普通求职活动、旧版回执和待入库记录都不能代替它。

### 8. 手机上看进展，长期记录留在自己手里

活动保存在本机 SQLite，可以离线查看生成的 HTML，也可以导出备份。想在路上查看，按[部署指南](widget/README.md)设置只读网页看板，再添加到手机主屏幕。

电脑暂时离线时，网页也能显示近期写进 Notion Inbox 的活动，并标记「待入库」。本机同步成功后再核对入库状态。你可以选择同步哪些模块、显示什么别名，以及排除哪些敏感分类。发给在线助手或写进 Notion 的内容会离开本机。

<p align="center">
  <a href="./docs/images/demo-mobile-zh-cn.gif"><img src="./docs/images/demo-mobile-zh-cn.gif" width="252" alt="手机端查看当天概览和重点卡" /></a>
  <br />
  <sub>手机看板演示 · 虚构数据</sub>
</p>

## 手动安装

从仓库根目录开始。还没有源码就先下载解压，或用 Git 获取。

```sh
git clone https://github.com/LIU423/DailyTrack.git
cd DailyTrack
```

激活独立的 **Python 3.12** 环境，再安装。使用 Conda 时可先运行 `conda env create -f environment.yml`，再运行 `conda activate dailytrack`。只用本地报告可以跳过 Node.js 和 Notion。

```sh
python -m pip install -e .
```

<details>
<summary>复制运行第一条模拟记录，生成 walk.html</summary>

在仓库根目录运行 `python`，把下面整段粘进 Python 交互窗口。每次都会新建一个临时目录，只给示例命令使用。打开最后打印的路径，查看 `Walking` 下的 `Walked over 7,000 steps`。输入 `exit()` 返回终端。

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

### 开始记自己的日记

```sh
python -m life_os setup
```

首次运行会在 `~/.personal-life-os` 创建 `life-os.sqlite3` 和 `dailytrack.html`。新库没有预设模块，先告诉助手你想记的第一类事，例如「运动 → 散步」。也可以自己用 `module create` 和 `module configure` 建好分类，再按[命令格式](docs/CONTRACTS.md#m3-records-and-corrections)用 `submit` 提交活动。

- **目录和日期。** 自选目录时，在同一终端给所有命令设置 `LIFE_OS_DATA_DIR`，指向仓库外的目录。`setup --data-dir` 只对当次生效。报告时区默认 `Asia/Shanghai`，可用 `LIFE_OS_TIMEZONE` 修改。
- **保存与换机。** HTML 是含明细的静态快照。用 `python -m life_os report html ../review-01.html` 生成新文件，每次换文件名，勿将报告和数据库放进 Git。换机或重新开始前，用 `exchange export` 备份，另存计划和同步配置。完整恢复先在新目录初始化空库，再用 `exchange import` 加 `--dry-run` 预检。确认恢复前保留原目录。[备份与恢复](docs/CONTRACTS.md#m6-local-snapshot-exchange-format-1)

## 网页看板演示

只想看效果，在源码根目录用 **Node.js 22+** 运行以下命令，无需安装 Python 或连接账号。

```sh
node widget/dev.js --demo
```

打开[重点已完成](http://127.0.0.1:8787/?m12=revised_focus_complete&lang=zh-CN)或[全天休息](http://127.0.0.1:8787/?m12=range_rest_hides_prior_plan&lang=zh-CN)，从「概览」切到「矩阵」。这里展示另一组虚构数据，读不到你的 `walk.html`。宿主若有浏览器侧栏，也可以在那里打开链接。按 `Ctrl+C` 停止演示。

## 需要跨设备时再接入 Notion

1. 按[配置指南](docs/NOTION_SETUP.md)准备私有的 Inbox、Modules 和 Daily Summary，运行 `python -m life_os setup --notion`。向导生成本地配置和只读提示词，默认关闭实际同步。按指南配置令牌、启用 `live_enabled`，先用测试数据预览导入结果，再按[助手工作流](docs/NOTION_WORKFLOW.md)授权写入。
2. 助手按已批准的分类映射把脱敏活动放进 **Inbox**。此时只是暂存。本机 `notion pull` 或 `notion sync` 导入成功后，核对该行「已入库」和命令 ID。Inbox 不会把整段日记或标题复制成本地备注。更正已导入的活动走本地修订。
3. `notion sync` 还会发布获准的汇总。按[部署指南](widget/README.md)配置 Widget State 和只读 PWA，查看同步后的状态。重点卡需要配置 `planning_manifest`，通过 Inbox 确认重点时，还要升级该表并填入计划预览里的重点引用。文字建议可另接 Advice。网页可能先显示待入库行。是否更新以实际页面为准。手动同步验证通过后，可选用指南中的 Windows 定时任务。

<details>
<summary>让助手通过 Inbox 新建分类或迁移旧记录</summary>

默认只能按已有映射记活动。要新建模块或子模块，先授权升级 Inbox，运行 `notion upgrade-inbox` 并另行开启 `inbox.auto_promote`，重新生成助手提示词。确认名称、父级和新路由后，获准的 `module.promote` 导入会创建模块、配置活动类型并登记路由。仅新建时留空 `migrate_source_ids`。迁移要单独确认并先备份，指定的旧活动会换 ID，原修订会被移除。[具体条件](docs/CONTRACTS.md#可选模块提升与历史回填)

</details>

## 常见问题

**一定要连 Notion 吗？** 不需要。本地命令和 HTML 可以独立使用。发给在线助手或写进 Notion 的内容会离开本机，请先去掉敏感信息。

**只有聊天助手可以吗？** 可以先整理和讨论明天的安排。保存到本机需要你或获准的助手运行命令。

**为什么看板上找不到？** 先用 `python -m life_os activity list` 核对同一目录里的记录和发生日期。只有聊天稿或待入库行时，先完成提交或导入。已经入库就打开新生成的 HTML，或核对网页的同步时间和显示范围。重复运行 `setup` 不会刷新已有报告。
