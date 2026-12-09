# DailyTrack

我想保留每天那几句回执，又不想为了记一件小事去填一张表。DailyTrack 把日常记录收进本地 SQLite，再用看板回看近 7 天和 30 天。没安排、没反馈和明确没做，不会显示成同一种状态。

![DailyTrack 看板总览（合成示例数据）](docs/images/pwa-overview.png)

## 先看看

装有 Node.js 22 或更新版本时，在仓库根目录运行：

```sh
node widget/dev.js --demo
```

打开 [本地看板](http://127.0.0.1:8787/)。演示只用合成数据，不需要 Notion、账号或令牌，也不会连接你的个人数据库。

打开[当日重点已完成](http://127.0.0.1:8787/?m12=revised_focus_complete)或[全天休息](http://127.0.0.1:8787/?m12=range_rest_hides_prior_plan)的合成示例，切换「概览」和「矩阵」查看当天安排与活动回执。全天休息时仍能查看主动记录。

## 开始记录

你可以只用本地版本。下面两种安装方式任选其一。

**用 Conda：**

```sh
conda env create -f environment.yml
conda activate dailytrack
python -m pip install -e .
python -m life_os setup
```

**已有 Python 3.12：** 先创建并激活自己的虚拟环境，再运行：

```sh
python -m pip install -e .
python -m life_os setup
```

`setup` 会打印本地数据库和离线 HTML 看板的位置。默认目录在用户目录下的 `.personal-life-os`，可以用 `--data-dir` 指定仓库外的目录。首次生成的个人看板为空；想先看有数据的样子，用上面的演示。初始化后，可以按[本地回执指南](docs/AGENT_INTAKE_SOP.md)让有本机权限的 AI 助手建模块和录入记录。不用为了开始使用就部署网页。

## 也可以从手机记

如果习惯在 ChatGPT 里写回执，可选接入 Notion。实际回执先进入 Notion Inbox 作为待办的导入记录；本机同步时校验并去重，再写入 SQLite。离线看板从本地数据库生成，在线只读看板读取你明确允许发布的摘要。提醒、建议与实际完成情况分开，不把计划算成完成。

```sh
python -m life_os setup --notion
```

向导需要你已经建好并授权 Inbox、Modules 和 Daily Summary。它生成本地配置和提示模板，但不建 Notion 数据源、不索取令牌，也不开启同步或注册提醒。接下来按 [Notion 配置步骤](docs/NOTION_SETUP.md)做预演；如果要开手机 PWA，另见[部署说明](widget/README.md)。

## 做日计划

弹性计划是可选功能。用 v1 清单设置休息和当天重点，在本机运行 `life-os planning preview` 核对。重点完成需要与当前修订匹配的已确认回执。要将计划同步到可选的 Notion 看板，按[弹性计划契约](docs/ELASTIC_PLANNING_CONTRACT.md)配置清单与目的地。

## 数据放在哪

SQLite 是事实来源。你可以保持完全离线；需要在线查看时，只同步你选择的模块，并尽量使用不含隐私的标题。个人数据库、备份、Notion 令牌和机器配置不要提交到 Git。仓库里的演示数据与截图都是合成示例。

## 开发记录

- 2026-11-04：开始设计在本机保存日常记录的工作流。
- 2026-11-17 至 19 日：加入活动记录、7/30 日汇总和离线看板。
- 2026-11-26：接上 Notion Inbox，并加入独立 PWA 看板。
- 2026-12-02：简化首次配置，区分没安排、未反馈和明确没做。

[MIT License](LICENSE)
