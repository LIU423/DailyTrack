# 日计划与重点回执契约 v1

## 本地预览

在仓库根目录使用已激活的 Python 环境与临时合成库运行。省略 `--date` 时取来源截止时间在清单时区的本地日期。省略 `--as-of` 时用运行时刻。省略 `--plan` 时返回 UTC 的旧数据兼容结果。`--json` 须置于子命令前，输出沿用 CLI v1 envelope，以下字段在 `result` 内。

```powershell
$env:PYTHONPATH = (Resolve-Path -LiteralPath src).Path
$env:LIFE_OS_DATA_DIR = Join-Path ([IO.Path]::GetTempPath()) "dailytrack-m12-a-$([guid]::NewGuid())"
python -m life_os db init
python -m life_os --json planning preview --plan examples/elastic-planning.synthetic.json --date 2025-07-03 --as-of 2025-07-03T19:00:00+08:00
```

计划输入示例见 [合成清单](../examples/elastic-planning.synthetic.json)。输入是 UTF-8 JSON。清单由调用方维护，并作为日计划唯一输入。创建或撤销未来休息例外时更新清单的 `exceptions`。本地读取、预览和经授权的写入命令见下文。

| 字段 | 语义 |
| --- | --- |
| `schema_version` | 整数 `1`。未知版本报 `UNSUPPORTED_VERSION`。 |
| `timezone` | IANA 时区。日期统一用 `YYYY-MM-DD`，时间戳含明确偏移。 |
| `weekly` | 可选，键为 `mon` 至 `sun`，值为 `work`、`rest`、`rest_am`、`rest_pm`。缺省日期为工作日，周末也一样。 |
| `exceptions` | 可选。`start_date`、`end_date` 两端包含，单日时两者相同。`mode` 覆盖周偏好。重叠相同安排合并，重叠不同安排当天降级。撤销范围中的一天可把范围拆成两段。 |
| `plans` | 可选。每项有 `date`、正整数 `revision`、`issued_at` 和 `focus`。`focus` 为 `null` 或一个 `{delivery_id, label}`，`delivery_id` 为小写 UUIDv4，`label` 为 1–60 字符的简短标题，供获准的看板使用。 |

同日、同修订、相同内容的重复项幂等，内容冲突报 `CONFLICT`。换重点时追加更高修订和更晚的 `issued_at`，保留旧修订。预览按来源截止时间选可见的最高修订。`as_of` 约束计划修订和活动的可见性，休息安排来自传入清单的当前内容。全日休息遮蔽当天重点。`rest_am` 留下半日，`rest_pm` 留上半日，二者最多保留一个核心交付。次日独立取计划，休息、未排和未做均不会自动产生补课任务。

## 活动证据

现有 `activity.record` 通过 `life-os submit FILE` 入库。对用户已经确认的具体交付，把预览的 `focus.evidence_ref` 完整填写到既有的 `payload.confirmation.reference`。其余字段继续遵守 [M3 活动契约](CONTRACTS.md#m3-records-and-corrections)，其中 `occurred_at` 记录发生时刻，`confirmation.confirmed_at` 记录确认时刻。预览只读 SQLite。

关联必须匹配 `dailytrack:focus:v1:<date>:<revision>:<delivery_id>`。发生时刻按清单时区归属目标日。显式确认最早可在活动发生且当前修订生效时记录，确认和 SQLite 入库均须在来源截止时间之内。如果换重点之前已经做过新交付，仍须对新修订显式确认该交付。旧版数据可照常读写。Advice、仅暂存在 Inbox 的行、同模块完成、选做项目、标题相似、部分完成及无显式确认的验证均不能点亮重点。Notion Inbox 的可选重点关联与原始来源分别保存在 confirmation.reference 和 provenance.source_ref，见下文。

每个活动取截止时刻可见的最新入库修订。显式更正可以撤销关联或改变判断，旧回执仍保存在原修订。允许晚确认或晚入库，证据仍归原发生日期和原计划修订。重跑同一活动命令使用原回执。独立证据同时明确 `complete` 与 `incomplete` 时降级为未知，需核对对应活动后更正。

## 看板投影

固定输入以 [合成清单](../examples/elastic-planning.synthetic.json) 为准。后端输出及过期案例见 [合成展示样例](../examples/elastic-planning-projection.synthetic.json)。样例的 `render_at` 是模拟页面时间，`use_for_today` 是消费方验收期望。页面直接消费经过后端校验的枚举。

| 输出字段 | 类型与语义 |
| --- | --- |
| `schema_version`, `marker` | `1`、`DAILYTRACK_ELASTIC_PLANNING_V1`。 |
| `date`, `timezone`, `as_of` | 本地计划日期、IANA 时区、UTC 来源截止时间。 |
| `day_mode` | `work`、`rest`、`rest_am`、`rest_pm` 或 `null`。`null` 表示无可信当天安排。 |
| `plan_revision` | 正整数或 `null`，全日休息时为 `null`。 |
| `focus` | `null` 或 `{delivery_id, label, evidence_ref}`。页面可显示 `label`，关联字段供受控入库。 |
| `focus_status` | `rest` 全天休息，`unplanned` 当前修订明确未排，`unknown` 无充分证据，`incomplete` 明确未做，`complete` 确认已完成。 |
| `warnings` | 空数组，或 `conflicting_schedule`（休息例外冲突）、`conflicting_evidence`（明确结论冲突）、`evidence_unavailable`（本地事实库尚不存在）。 |

当天卡需同时检查 `date` 与 `as_of` 在 `timezone` 下的日期都等于渲染时刻的当地日期，且 `as_of` 不在未来。过期、未来、缺少 M12 字段、版本未知或结构无效时隐藏当天重点状态，保留旧看板和原始事实的日期。历史视图可按原日期呈现，完成仅在同一片段的 `focus_status == "complete"` 时显示。无有效 Advice 或同日卡冲突时沿用现有 Advice 降级。全天休息可与主动记录的真实活动并存，Matrix 及统计仍读原有事实。

旧 Widget State 与 Advice v1 继续独立使用。样例使用合成数据。运行 `python -m pytest -q tests/test_m12.py tests/test_m12_c.py` 验证本机预览和同步，测试使用临时 `LIFE_OS_DATA_DIR`。

## M12-C 本机写入与同步

清单由单一本机写入方维护。先生成仓库外候选 JSON，使用原 `planning preview` 逐日核对。需要验证旧计划时，用修订生效期间的 `--as-of` 预览。经授权后运行以下命令。

```powershell
python -m life_os --json planning apply --plan '<现有清单文件>' --candidate '<候选文件>'
python -m life_os --json planning preview --plan '<现有清单文件>' --date '<当地日期>'
```

`apply` 验证两份 v1 清单，要求保留时区与全部已签发修订，同日新修订须追加在旧历史之后。相同清单返回 `changed: false`。成功时原子替换现有文件。休息例外仍以更新后的现有清单为准。不存在的清单可从合成示例复制一份后调整。

在本机 Notion 配置的顶层填可选 `planning_manifest`，其值为清单文件路径。相对路径以配置文件所在目录为准，清单时区须等于 `scope.timezone`。Widget 发布须配置 `destination.widget_state_page_id`。Advice 写入与展示分别使用获批的 `destination.advice_data_source_id` 和服务端 `ADVICE_DATA_SOURCE_ID`。发布预演用 `life-os notion push --dry-run --config FILE`，有效 Widget 内容见 `widget_snapshot.snapshot`。缺少配置时继续生成旧快照；单独 push 时，配置的清单读取或校验失败将返回 `planning_status: unavailable`，仍发布原有统计。

### Inbox 重点回执

在隔离 Inbox 具备 schema 写权限时运行 `life-os notion upgrade-inbox --config FILE`。配置了 `planning_manifest` 时，命令在既有升级之外确保可选 `focus_ref` 为 `rich_text`。旧 Inbox 或空值继续使用原回执格式。已确认的 `activity.record` 才能带重点关联。发送方从本机预览复制完整 `focus.evidence_ref`；本机核对 UUID、修订、本地发生日期及确认时间，确认须在发生和修订生效之后或同时。Inbox 的 confirmed_at 统一使用 UTC 分钟。有效关联写入 `confirmation.reference`，原 Inbox 来源仍保存在 `provenance.source_ref`。旧修订回执可按原日补录。回写重试复用原命令和入库时间；普通活动、选做与部分完成依旧按原口径记录。

格式错误返回 `invalid_row`，无法在已配置清单匹配的关联返回 `local_rejected`。配置文件指向的清单暂不可用时，保留关联行的待入库状态以供重试。已提交成功的命令按 SQLite 原指纹回写，清单变更不会创建第二份回执。

### Widget State 出站白名单

原有 `DAILYTRACK_WIDGET_SNAPSHOT_V1` 可选增加 `planning` 和 `planning_days`。后者最多包含计划截点所在时区的最近 30 个自然日，包含当天及该窗口内有有效修订或休息安排的日子。每个片段只含上表的 v1 字段，其中 `focus` 严格限 `delivery_id`、获批脱敏短 `label`、`evidence_ref`，两个标识为 v1 协议引用。重点判断只使用当前获批统计范围内、已确认入库的活动，敏感分支按现有规则排除。清单路径、完整清单、事件及内部模块 ID、确认人、凭据与原始备注均留在本机。实际同步按拉取完成的精确时刻取计划和重点证据，原统计仍沿用 UTC 分钟截点。显式传入 `--as-of` 时以传入时刻计算重点。

本机同步按 Widget State 现有标记查找唯一代码块，创建或就地更新并回读。PWA 验证投影片段，忽略未知版本、缺字段、跨时区、过期当天或未来片段。不从 Inbox 的临时叠加推断重点，也不消费实网传来的 `render_at`。可信全休计划或当天重点已替换时隐藏冲突的同日 Advice；无有效计划时保留原 Advice 回退规则。旧活动和已发生日期仍按原视图展示。
