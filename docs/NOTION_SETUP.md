## 进阶设置：连接 Notion、ChatGPT、自动同步与在线看板

如果只需要纯本地使用，可以跳过这一节。

### 第 1 步：准备 Notion 数据源与令牌

1. 在 Notion 私有空间按 [三表契约](CONTRACTS.md#m9-notion-adapter-contract-draft) 准备 `Inbox`、`Modules`、`Daily Summary` 三张数据源。
2. 如需在线 PWA 看板，另建一个私有后台页记录其页面 ID 作为 `widget_state_page_id`。
3. 如需在看板显示行动建议，另建含 `title`、`target_date`、`bullets`、`generated_at` 四列的 `Advice` 数据源。
4. 在 Notion 创建一个 Internal Integration，**只授权上述页面和数据源**，把令牌存入本机用户环境变量（不要写进任何文件或仓库）：

```powershell
[Environment]::SetEnvironmentVariable('NOTION_TOKEN', 'ntn_你的令牌', 'User')
```

### 第 2 步：在仓库外创建配置文件

把配置文件保存在仓库外（例如 `D:\DailyTrack-Data\notion.local.json`）。下面是合成示例，把所有 UUID 换成你的实际值（`directory.*.source_id` 首次随机生成 `module:<uuidv4>` 后保持固定，不要使用本地模块 UUID）：

```json
{
  "live_enabled": true,
  "scope": {
    "timezone": "Asia/Shanghai",
    "summary_approved": true,
    "summary_module_ids": [
      "11111111-1111-4111-8111-111111111111"
    ],
    "directory": {
      "11111111-1111-4111-8111-111111111111": {
        "source_id": "module:22222222-2222-4222-8222-222222222222",
        "alias": "英语练习",
        "schedule": {
          "effective_from": "2026-12-01",
          "weekdays": [1, 2, 3, 4, 5, 6, 7]
        }
      }
    },
    "sensitive_branch_ids": [],
    "sensitive_history_ids": []
  },
  "destination": {
    "modules_data_source_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    "summary_data_source_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    "widget_state_page_id": "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    "advice_data_source_id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
  },
  "inbox": {
    "data_source_id": "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
    "routes": {
      "english": {
        "module_id": "11111111-1111-4111-8111-111111111111",
        "event_type_id": "44444444-4444-4444-8444-444444444444",
        "definition_revision": 1,
        "confirmer_alias": "本人确认",
        "timezone": "Asia/Shanghai",
        "enabled": true,
        "label": "英语练习"
      }
    }
  },
  "workflow": {
    "morning_at": "08:30",
    "evening_at": "20:15",
    "main_routes": {
      "english": "english"
    },
    "optional_routes": []
  }
}
```

几个关键字段说明：

- **`schedule`（可选）**：填写 `effective_from`（`YYYY-MM-DD`）和 `weekdays`（ISO 星期 `1`–`7`，`1` 是周一、`7` 是周日；`[]` 表示明确未排；也可写成按生效日排列的规则数组）。只对 `effective_from` 当天及之后生效，不倒推历史。
- **`dashboard_page_id`（可选）**：如果还想在 Notion 页面顶部放一份概览，填该页面 ID；程序只管理自己写入的顶部块，不碰下方你自建的内容和子数据库。
- **`sensitive_branch_ids` / `sensitive_history_ids`**：前者排除整个分支及所有后代，后者继续排除已移出敏感分支但含敏感历史的节点。
- **路由停用**：修改绑定时新建 `route_key`，把旧路由改 `"enabled": false`，保留原绑定供旧回执恢复。
- **模块提升（默认关闭）**：启用前先跑 `life-os notion upgrade-inbox --config FILE`，再在 `inbox` 中设 `"auto_promote": true`（可选 `fallback_route` 与 `confirmer_alias`）并重新生成提示词。规则见 [提升与回填契约](CONTRACTS.md#可选模块提升与历史回填)。

### 第 3 步：生成 ChatGPT 提示词模板

用 `--output` 直接写 UTF-8 文件到仓库外（避免 Windows PowerShell 控制台编码乱码），打开后全选复制：

```powershell
python -m life_os notion prompt --config 'D:\DailyTrack-Data\notion.local.json' --template project --output 'D:\DailyTrack-Data\prompts\project.md'
python -m life_os notion prompt --config 'D:\DailyTrack-Data\notion.local.json' --template morning --output 'D:\DailyTrack-Data\prompts\morning.md'
python -m life_os notion prompt --config 'D:\DailyTrack-Data\notion.local.json' --template evening --output 'D:\DailyTrack-Data\prompts\evening.md'
python -m life_os notion prompt --config 'D:\DailyTrack-Data\notion.local.json' --template friday --output 'D:\DailyTrack-Data\prompts\friday.md'
```

默认全部是只读预演版。核实本机模块和路由后，如要让 `project` 或 `evening` 具备写入指令，再加 `--enable-writes` 输出到新文件名。完整安装和验收步骤见 [NOTION_WORKFLOW.md](NOTION_WORKFLOW.md)。

### 第 4 步：预览、同步与核对

首次连接先跑只读预览：

```powershell
# 预览待拉取的 Inbox 行（不写 SQLite，不改 Notion）
life-os --json notion pull --config 'D:\DailyTrack-Data\notion.local.json' --dry-run

# 预览即将发布的目录、摘要、快照和看板块（零网络请求）
life-os --json notion push --config 'D:\DailyTrack-Data\notion.local.json' --dry-run
```

确认无误后再执行完整同步与只读核对：

```powershell
# 拉取 Inbox -> 入库并回写状态 -> 发布目录、摘要与快照 -> 可选生成本地 HTML
life-os --json notion sync --config 'D:\DailyTrack-Data\notion.local.json' --html 'D:\DailyTrack-Data\reports\latest.html'

# 只读核对远端状态、批次一致性和残留页
life-os --json notion reconcile --config 'D:\DailyTrack-Data\notion.local.json'
```

同目录会自动维护 `<配置文件名>.state.local.json`，记录未确认创建、受管块 ID 和快照块 ID，请勿删除，也不要对同一目标同时跑两个同步进程。

### 第 5 步：配置 Windows 静默自动同步（可选）

计划任务通过所选 Python 环境的 `pythonw.exe` 静默启动 `notion sync`，不弹黑框。默认在登录后 30 秒、睡眠唤醒后 20 秒执行，并用 `IgnoreNew` 防止并发重叠；加 `-IntervalMinutes 60` 可增加独立定时补跑。

```powershell
# 1. 手动预演脚本
.\scripts\notion-sync.ps1 `
  -ConfigPath 'D:\DailyTrack-Data\notion.local.json' `
  -DataDir 'D:\DailyTrack-Data' `
  -PythonPath '你的 dailytrack 环境\python.exe' `
  -DryRun

# 2. 预览计划任务配置（不改系统）
.\scripts\register-notion-sync-task.ps1 `
  -ConfigPath 'D:\DailyTrack-Data\notion.local.json' `
  -DataDir 'D:\DailyTrack-Data' `
  -PythonPath '你的 dailytrack 环境\python.exe' `
  -HtmlDir 'D:\DailyTrack-Data\reports' `
  -LogFile 'D:\DailyTrack-Data\logs\notion-sync.jsonl' `
  -Preview

# 3. 正式注册（可另加 -IntervalMinutes 60）
.\scripts\register-notion-sync-task.ps1 `
  -ConfigPath 'D:\DailyTrack-Data\notion.local.json' `
  -DataDir 'D:\DailyTrack-Data' `
  -PythonPath '你的 dailytrack 环境\python.exe' `
  -HtmlDir 'D:\DailyTrack-Data\reports' `
  -LogFile 'D:\DailyTrack-Data\logs\notion-sync.jsonl'

# 移除计划任务
.\scripts\register-notion-sync-task.ps1 -Unregister
```

### 第 6 步：部署在线只读看板（PWA，可选）

完整环境变量与部署步骤见 [widget/README.md](../widget/README.md)，核心只需三步：

1. 在本地 `notion.local.json` 配好 `destination.widget_state_page_id`（以及可选的 `advice_data_source_id`），跑一次 `life-os notion sync`。
2. 把 `widget/` 部署到 Cloudflare Workers 或 Vercel，并在服务端设置加密变量（`NOTION_TOKEN`、`WIDGET_KEY`、`INBOX_DATA_SOURCE_ID`、`WIDGET_STATE_PAGE_ID`，以及可选的 `ADVICE_DATA_SOURCE_ID`、`ROUTE_MAP`）。
3. 在手机或电脑浏览器打开一次解锁链接 `https://<你的域名>/?k=<WIDGET_KEY>`（服务端写入 `HttpOnly; Secure` Cookie 并立即跳回干净的 `/` 地址，不把密钥留在地址栏），再添加到主屏。
