# MACC · 多 Agent 审批中心

一个运行在本地的小型控制台，把多个 AI CLI（Codex、CodeBuddy、Claude Code、OpenCode）的**工具审批请求**统一聚合到同一个网页里，支持人工批准/拒绝、权限模式设置、托管终端、审批历史与会话日志。界面是手绘素描本风格，桌面与手机都能用。

| 审批主界面 | 托管终端 | 审批历史 |
| --- | --- | --- |
| ![审批主界面](design-demos/sketchbook-desktop.png) | ![托管终端](design-demos/sketchbook-terminal-codex.png) | ![审批历史](design-demos/sketchbook-history.png) |

## 功能

- **审批队列**：各 CLI 的工具调用请求集中到一个队列，显示项目目录与会话，支持批准 / 拒绝、批量批准、按 Agent 筛选、红黄绿状态灯。
- **权限模式**：把「自动审批」换成「直接设置各 CLI 的原生权限档位」（写入其全局配置并自动备份 `.macc.bak`）。档位为 `manual` 的请求才进入人工队列，`yolo / allow` 档位直接放行。
- **托管终端**：在页面里启动各 CLI（PTY 托管），看到与本地终端一致的画面（含 TUI、颜色、光标），可直接键盘输入；支持工作目录系统选择与最近缓存、缩放缩略窗（可拖动、边缘吸附、悬停展开、边框缩放）、自动贴底、右下角回到底部、`Ctrl+Shift+V` 粘贴真实文件路径。
- **审批历史**：SQLite 持久化每条审批（人工批准/拒绝、超时、自动放行），按项目 + Agent 分组，支持搜索、分页与详情查看。
- **会话日志**：读取各 CLI 落盘的会话 JSONL，按会话展示最近的对话/工具记录。
- **移动端**：响应式布局，320–390px 下不溢出。

## 支持的工具与接入状态

| Agent | 审批事件接入 | 权限模式设置 | 备注 |
| --- | --- | --- | --- |
| CodeBuddy | ✅ Hooks | ✅ `settings.json` | 全链路可用 |
| OpenCode | ✅ 全局插件 | ✅ `opencode.json` | 审批插件已端到端实测 |
| Claude Code | ✅ Hooks（事件可达） | ✅ `settings.json` | 订阅到期时无法触发工具审批，机制正常 |
| Codex | ⚠️ 待 app-server | ✅ `config.toml` | 权限可设；审批事件需 app-server 接入 |
| Trae | ❌ | ❌ | GUI IDE，无 CLI 接口，已移除 |

权限档位（示例）：

| Agent | 逐条审批 | 自动审查 | YOLO 全放行 |
| --- | --- | --- | --- |
| Codex | `approval_policy="on-request"`, `sandbox_mode="workspace-write"` | 只读档（`read-only`） | `approval_policy="never"`, `sandbox_mode="danger-full-access"` |
| Claude / CodeBuddy | `default` | `acceptEdits` / `plan` / `dontAsk` | `bypassPermissions` |
| OpenCode | `ask` | — | `allow` |

> 设置只对新启动的会话生效；运行中的 CLI 需要重启或在其自身界面切档。

## 快速开始

环境：Python 3.11+（推荐 [uv](https://docs.astral.sh/uv/) 或 pip），Linux 桌面环境。

```bash
# 安装依赖
uv sync            # 或 pip install -e .

# 启动服务（默认 0.0.0.0:8700）
uv run python -m backend.app.main
```

启动后会打印随机令牌，并在 `~/.config/macc/bridge.json` 写入 `{"base","token"}`（也可用 `MACC_TOKEN=<token>` 固定）。然后打开：

```text
http://127.0.0.1:8700/?token=<token>
```

手机在同一局域网访问 `http://<本机 IP>:8700/?token=<token>`。

### 接入各 CLI 的 Hook

```bash
# Claude Code / CodeBuddy（写入各自 settings.json，自动备份）
uv run python scripts/install-hooks.py claude
uv run python scripts/install-hooks.py codebuddy

# OpenCode（全局审批插件）
mkdir -p ~/.config/opencode/plugins
cp integrations/opencode/macc-approval.js ~/.config/opencode/plugins/
```

Hook 把审批事件转发到本地 Hook Bridge（`backend/app/runtime/hook_bridge.py`），页面即可统一处理。

## 目录结构（精简）

```
backend/app/main.py            # 入口：Hook Bridge + 静态页面 + 权限/历史/终端 API
backend/app/runtime/hook_bridge.py
backend/app/permissions/profiles.py   # 各 CLI 原生权限档位读写
backend/app/history/store.py          # 审批历史 SQLite
backend/app/sessions/logs.py          # 会话日志读取
backend/app/terminals/manager.py      # PTY 托管终端
backend/app/clipboard.py              # 系统剪贴板文件路径
backend/app/dialogs.py                # 系统目录选择 + 工作区缓存
backend/app/static/index.html         # 单文件网页（无框架，Sketchbook 风格）
scripts/                              # Hook 安装/转发/探测脚本
integrations/opencode/macc-approval.js
backend/tests/                        # pytest 用例
```

## 测试

```bash
uv run pytest -q backend/tests
```

## 安全说明

- 所有接口都需要令牌（`x-hook-token` 或 `Authorization: Bearer`）；令牌随机生成并保存在 `~/.config/macc/`（0600）。
- 服务默认监听 `0.0.0.0` 便于手机访问；请不要把端口直接暴露到公网。
- 审批历史保存于 `data/macc.sqlite3`（已加入 `.gitignore`），不会随仓库提交。

## License

MIT