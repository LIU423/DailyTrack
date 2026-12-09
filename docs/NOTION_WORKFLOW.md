# DailyTrack Notion 工作流 v1

契约标识 `dailytrack-notion-workflow/v1`。本页定义四个入口共享的行为。字段级约束见 [Notion 接口契约](CONTRACTS.md#m9-notion-adapter-contract-draft)。

## 共享规则

- 本地 SQLite 保存活动事实。Inbox 暂存活动，Daily Summary 与 Widget State 提供只读投影，Advice 只用于展示。精力、原始备注和无字段的数值留在回执。概数保留原意，敏感及未授权内容排除在云端工作流之外。
- 同一份回执交由一个入口处理。提醒、草稿、普通讨论、测试和预演均为零写入。旧版明确标注不自动同步的回执保留原样。仅在显式启用写入后，实际提交才授权写入。Dot 接手先查已有结果，复用原回执。
- 同一事实一行。按原回执日期、事项和路由检查待入库与已入库，白天已记则复用，已有细项覆盖则省略总项。独立活动各有自己的 `source_id`，重试固定原 ID 和 `issued_at`。冲突只暂停该项，已有活动的更正走 [本地流程](AGENT_INTAKE_SOP.md)。结果不明时先查原 ID。
- 保留原回执日期。实际发生时间用 `reported`。仅有日期且获准采用记账约定时，用路由时区当地 22:00 的 `date_convention`。空白不造行，跳过保留原意，部分完成使用 `partial`。普通步行与训练、英语与声音各按实际证据判断。
- 优先最具体的获批活跃路由，其次是明确归属的获批上级。授权记录的常规非敏感新主题可暂挂到获批兜底路由，统一使用 `[主题]` 标题，计入该路由。模块与迁移历史分别授权。只建模块时 `migrate_source_ids` 留空。迁移会替换本地活动 ID 并清除旧修订。提升回读为待入库或已入库后，才暂存使用新路由且 `issued_at` 严格更晚的活动。以实际逐行状态验收。

## 四份模板

| 模板 | 行为 |
| --- | --- |
| `project` 项目记录入口 | 回顾和咨询留在聊天。普通复盘结束无自动发布。单独发布或更新建议须明确授权。 |
| `morning` 晨间行动 | 按运行日和配置时区精确查当天 Advice，沿用唯一有效卡的重点，补齐已配置主线。缺少有效卡时发原版晨卡。Daily Summary 需两条完整同批，只作事实参考，过期时保留原截点。 |
| `evening` 晚间表单及提交 | 同一对话收一次六项回执。无原生表单时用 1–6 短码。可写版使用「提交并同步到看板」，其下一轮消息包含原日期、实填字段、授权、目标、路由、查重和重试规则。Inbox 暂存和 Advice 发布分别执行、分别回报。 |
| `friday` 周五复盘 | 附于周五晨卡，取配置时区上周五至本周四七个完整自然日。逐日核查证据，主题候选取按发生日期筛选、完整分页的授权 Inbox 标题。缺反馈记未知，分母不可靠时省略完成率。仅提议模块，无额外提醒或 Advice 写入。 |

晚间授权提交的 Advice 以原回执日期的次日为目标日。过期补填只处理合格活动，依据不足时保留回执。四字段保存一个重点、1–5 条脱敏行动、目标日和生成时间。按目标日查询并完整分页，内容相同复用、唯一同日卡不同则更新、多条冲突暂停。回读成功才称「已写入并核对」。看板实际读到才称「已显示」。看板先精确查询今日卡，查全后缺少可用卡时保留带标签的未来或过去卡。今日查询失败或结果不完整时隐藏 Advice。

## 生成与安装

在仓库外配置启用的数据源和路由，可选填写以下片段。代号换成已批准的路由，时区沿用 `scope.timezone`。缺少本机模块树或配置时保留主线占位。生成文件含运行目标标识，保存在仓库外。

```json
{
  "workflow": {
    "morning_at": "08:30",
    "evening_at": "20:15",
    "main_routes": {
      "development": "development",
      "english": "language",
      "exercise": "movement",
      "voice": "practice"
    },
    "optional_routes": ["photography"]
  }
}
```

在 dailytrack 环境中运行，确认 `LIFE_OS_DATA_DIR` 指向本次授权的库。输出上级目录须已存在。

```powershell
python -m life_os notion prompt --config '<本机配置文件>' --template project --output '<已有目录>/project.md'
python -m life_os notion prompt --config '<本机配置文件>' --template morning --output '<已有目录>/morning.md'
python -m life_os notion prompt --config '<本机配置文件>' --template evening --output '<已有目录>/evening.md'
python -m life_os notion prompt --config '<本机配置文件>' --template friday --output '<已有目录>/friday.md'
```

以上默认只读／预演。单独批准写入时，使用已启用 Inbox 且能核实本机路由的配置，为 `project` 或 `evening` 增加 `--enable-writes` 并输出到新文件。实际提交仍须用户授权。先用隔离的 ChatGPT 与 Notion 测试环境安装，晨卡提示后附周五模板，晚间使用晚间模板。客户端表单、真实按钮和工具权限需要实测。把晚间提交消息单独复制到隔离会话，核实它独立带齐目标、授权和去重规则。

## 验收清单

先用 fake 或隔离的合成配置。以实际读回验收。

| 场景 | 通过条件 |
| --- | --- |
| 提醒、未提交、预演、无工具 | 零写入。原回执日期与实填项保留。 |
| 一次晚间提交 | 活动与建议双结果。一侧失败时另一侧可独立确认。 |
| 同日重报 | 同事实一条，重试沿用 ID。同日独立活动可并存。 |
| 部分、空白、跳过 | 部分保留 `partial`，空白不造行，跳过保留原意。 |
| 跨午夜 | 活动按原回执日期，建议按原日期的次日，过期时不发布。 |
| Advice 同日更新 | 相同复用、唯一且不同更新、冲突暂停。精确查询确保当天卡优先。 |
| 晨卡 | 有效今日卡沿用重点。缺卡、冲突或无权限时发原版，零写入。 |
| 周五 | 排除本周五，按实际发生日完整分页。核对跨时区和后补活动。 |
| 同批提升及迁移 | 模块与迁移各有确认。只建时字段为空。活动严格晚于提升，逐行验收。 |

仍需客户端验收新版表单真实提交后的 Inbox＋Advice、有效今日卡被晨卡采用、定时触发权限、Android 原地表单和文字回退，以及已部署看板读取实际数据源的行为。合成测试覆盖本地渲染和选择逻辑。

## M12-C 弹性计划与重点回执模板

使用隔离测试配置生成 `planning` 模板。配置与出站白名单见 [弹性计划契约](ELASTIC_PLANNING_CONTRACT.md#m12-c-本机写入与同步)。

```powershell
python -m life_os notion prompt --config '<测试配置文件>' --template planning
python -m life_os notion prompt --config '<测试配置文件>' --template planning --enable-writes --output '<已有目录>/planning.md'
```

默认输出只读预览。可写模板需要已启用的 Inbox、存有获批路由的本机库、有效 v1 清单、Advice 与 Widget State 目的地。缺少运行时权限时回显预览和待核对项。模板不包含清单路径、计划内容、活动回执或凭据。

本机指定入口执行 `planning apply` 与同步；Advice 和 Inbox 分别指定唯一提交方。同一目标日启用计划模板的 Advice 提交时，关闭其他入口对该日的 Advice 自动发布。先读本机预览，再按目标日查重、发布和回读 Advice。单独确认实际活动，按原日与原修订暂存 Inbox，保留原 ID 重跑。只有独立回执成功入库并生成有效投影后，Widget 才显示重点状态。全休省略同日 Advice 和补课安排，主动活动正常显示。
