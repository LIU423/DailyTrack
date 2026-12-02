# 日常回执入库指南

把当天的完成情况、偶发事项或指标发给能运行本地命令的 Agent，并明确说「请按这份指南入库」。Agent 收到授权后执行下面的流程。本文中的路径、模块和记录示例均为占位符或合成数据。

## 开始前

先按仓库根目录的 [README](../README.md) 安装 DailyTrack 并初始化自己的库。每次入库都显式指定仓库外的数据目录和已安装 DailyTrack 的 Python。把 `<FALLBACK_MODULE_PATH>` 改成用户选定的兜底模块完整树路径，把 `<IANA_TIMEZONE>` 改成回执和报告使用的时区（如 `Asia/Shanghai`）。可以把本指南复制到本地数据目录保存这些设置。下文的 README 和 `docs/CONTRACTS.md` 均以 DailyTrack 仓库根目录为准。

```powershell
$python = '<PYTHON_EXE>'
$env:LIFE_OS_DATA_DIR = '<LIFE_OS_DATA_DIR>'
$timezone = '<IANA_TIMEZONE>'
& $python -m life_os --json module list --include-inactive
```

`<LIFE_OS_DATA_DIR>` 应是包含已初始化 `life-os.sqlite3` 的目录。占位符未替换、目标库无法读取或身份不明确时先核实。入库过程中始终使用同一数据目录。

## 1. 读取当前模块树并归类

1. 每批先执行上面的只读查询。用返回的 `id` 和 `parent_id` 还原树，`parent_id` 为 `null` 的节点是根。用完整路径区分同名模块。只有 `effective_state` 为 `active` 的节点参与状态传导和写入。
2. 对本批涉及的每个节点（含状态传导涉及的节点），用实际模块 UUID 执行 `& $python -m life_os --json module config-history '<MODULE_ID>'`。新增活动或指标从该节点的最新配置选取事件或指标 UUID。把快照的 `revision` 填为 `definition_revision`，并核对模块列表的 `config_revision`。各节点使用自己的定义。定义不明确时核对配置，必要时请用户确认。
3. 无匹配模块的一次性杂事或偶发动态归入 `<FALLBACK_MODULE_PATH>`。从该兜底节点的当前配置选择动态事件，`completion_status` 为 `null`。兜底节点或定义未配置时，请用户确认归属及所需配置。
4. 无匹配模块的新长期主线或子线先暂停本批提交。请用户确认新节点的完整路径及其配置，用已确认的直接父节点 UUID 作为 `parent_id`。只有用户明确确认新建根模块时才填 `parent_id: null`。获批后逐个通过 `submit` 执行 `module.create`，再用创建回执返回的 UUID 执行 `module.configure`，最后重查模块树和配置。涉及敏感健康数据的配置还须有单独获批的隐私设计。

## 2. 按树整理完成状态

| 用户反馈 | `completion_status` |
| --- | --- |
| 完成 | `complete` |
| 未做 | `incomplete` |
| 未知或未反馈 | `unknown` |
| 只记动态，完成状态不适用 | `null` |

对每一层有子模块的节点都使用同一规则。处理前先核对父子各自的明确反馈，包含同日已经入库的明确反馈。

- **父模块明确未做。** 若子树没有另行确认的正向产出，父模块和所有有效启用的后代均记 `incomplete`。每条由传导得到的子项附上「父模块未做，子模块同步记为未做」。若子树已有明确的正向产出，停止从该父模块向整棵子树传导未做，按各项明确反馈记载。
- **父模块部分完成，或部分子项明确完成。** 已完成子项记 `complete`。只有用户明确说其余同父子项未做，才把所指的子项记为 `incomplete`。未反馈项保持 `unknown`。父模块有明确的独立状态时照录。「部分完成」由子项明细表达。
- **父模块完成，子项未说明。** 只记父模块 `complete`。
- **父模块未知。** 子项各自按明确反馈记录，未反馈的仍为 `unknown`。

未反馈而保持 `unknown` 的子项不用补写，也不覆盖已有的明确反馈。传导说明追加到事件定义已声明的文本 `fields.note`，保留原备注；定义没有该字段时，把说明附在可追溯的 `provenance.source_ref` 中。

合成示例：回执说「模型拼装做了一部分，底座拼好了，其余没做」。如果同父子项是「底座」和「外壳」，分别记 `complete` 和 `incomplete`。若回执只说「底座拼好了」，只记录底座，外壳保持未知。

## 3. 合并同日追加，修订已入库活动

同批按回执时区的日期、模块和具体事项合并追加反馈，以最终确认的状态和明细形成一条活动，再应用树规则。同日的独立活动和偶发动态分别记录。

提交前，对本批涉及的节点逐个执行 `& $python -m life_os --json activity list --module-id '<MODULE_ID>'`，查询活动的最新修订。把 `occurred_at` 转到回执时区，再按回执日期、事件定义和具体事项匹配。定义已更新时，从配置历史核对原定义。匹配不唯一时先核实目标记录。

同日同一事项在往批已经入库且需要更新时，用 `activity.correct` 追加修订：

- 使用原记录的 `event_id`，把当前 `revision` 填为 `expected_revision`，提供非空 `reason`、非空 `provenance.source_ref` 及完整替换内容和证据。
- 沿用原记录绑定的模块、事件定义和 `definition_revision`。更正 payload 省略这些绑定字段，并按原定义填写 `fields`。仅修订状态或备注时，将查询返回的 UTC `occurred_at` 转回 `occurred_offset` 指定的原偏移，保留同一时刻和 `source_timezone`。有新的用户确认时，用实际确认时间更新 `confirmation.confirmed_at`。
- 后续反馈推翻先前的传导依据时，重算受影响的子项，逐条更正需要撤回的传导结果。失去传导依据且仍未反馈的子项更正为 `unknown`。同一事项的状态更新始终走更正流程，避免产生相互冲突的活动。

## 4. 设置时间与证据，先脱敏再写文件

- **晚间回执和当日指标。** 用用户提交回执的实际时间作 `occurred_at`，带显式时区偏移。只有日期时，使用该回执日期在用户时区的 `22:00:00`，并带该日实际偏移。例如合成日期可写 `2030-04-18T22:00:00+08:00`。在已声明的文本 `fields.note` 中追加「按当日回执记」，保留原备注。活动无该字段或为独立指标时，改在 `provenance.source_ref` 的来源引用后加注。本流程的晚间回执与当日指标都填写 `occurred_at`。
- **指标。** 有明确数值且符合当前指标定义的类型、单位和范围时才用 `metric.record`。约数、估计值和区间保留为脱敏的回执文字。
- **证据。** 用户明确确认且可取得实际确认时间时，用 `evidence_status: confirmed`。在 `payload.confirmation` 提供确认者 `actor`、带偏移的 `confirmed_at`，以及可追溯的 `reference` 或确认表述 `statement`。从父项反馈推得的子项状态、未经确认的摘录或缺少确认时间的反馈，用 `unverified`、非空 `provenance.source_ref`，并省略 `confirmation`。`22:00` 是发生时间的记账约定，确认字段始终取实际证据。
- **健康和用药脱敏。** 敏感健康数据采集须先有单独获批的隐私设计。对允许记录状态的健康或用药模块，仅保留抽象完成状态。模块和定义名称、命令与回执的任何 JSON 字段都不得带具体药名、剂量、化验值或其他医疗细节，尤其是备注、确认表述、来源引用和更正原因。来源用脱敏的引用标识。生成或保存命令文件前完成脱敏。

## 5. 存档并逐条提交

1. 用回执时区的批次开始时间生成文件名时间戳（格式 `yyyyMMdd-HHmmss-fff`，如 `20300418-221005-123`）。在 `<LIFE_OS_DATA_DIR>/batches/batch-<BATCH_STAMP>/` 按依赖顺序编号保存命令。每条命令一个无 BOM 的 UTF-8 JSON 文件，包含完整的 `schema_version`、`command_id`、`command_type`、`issued_at`、`provenance` 和 `payload`。每个新命令生成新的 UUID。字段和示例见 [命令契约](CONTRACTS.md) 的 Command envelope 和 M3 records and corrections。
2. 逐个执行 `& $python -m life_os --json submit '<COMMAND_FILE>'`。只有退出码为 `0` 且 JSON 返回 `status: ok` 才继续。出错时停下后续提交，核对原因。遇到修订冲突先重查最新记录，再确定更正内容及版本。
3. 提交结果不明时，对同一库原样重试原命令文件，保留 `command_id`、`issued_at`、来源和内容，由库内的幂等回执防止重复入库。已成功的命令文件保留在本批目录中。后续修复从失败处继续，已成功的操作无需重新生成命令。

## 6. 自动生成并打开 HTML 看板

整批提交成功后，使用同一批次的时间戳、数据目录和时区生成本地看板。替换 `<BATCH_STAMP>` 后执行：

```powershell
$stamp = '<BATCH_STAMP>'
$reportDir = Join-Path $env:LIFE_OS_DATA_DIR 'reports'
New-Item -ItemType Directory -Path $reportDir -Force -ErrorAction Stop | Out-Null
$report = Join-Path $reportDir "dailytrack-$stamp.html"
& $python -m life_os report html $report --timezone $timezone
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $report -PathType Leaf)) {
    throw '看板生成失败。'
}
Invoke-Item -LiteralPath $report -ErrorAction Stop
```

报告命令需要新的 `.html` 文件名。如遇同名文件，用带新后缀的文件名重试。生成或打开报告失败时，向用户说明已入库的结果和看板错误，只重试看板步骤。报告含本地记录明细，与数据库和命令文件一同保存在仓库外。
