# MACC · 多 Agent 审批中心

一个运行在本地的小型控制台，把多个 AI CLI（Codex、CodeBuddy、Claude Code、OpenCode）的**工具审批请求**统一聚合到同一个网页里，支持人工批准/拒绝、权限模式设置、托管终端、审批历史与会话日志。界面是手绘素描本风格，桌面与手机都能用。

| 审批主界面 | 托管终端 | 审批历史 |
| --- | --- | --- |
| ![审批主界面](design-demos/sketchbook-desktop.png) | ![托管终端](design-demos/sketchbook-terminal-codex.png) | ![审批历史](design-demos/sketchbook-history.png) |

## 功能

- **审批队列**：各 CLI 的工具调用请求集中到一个队列，显示项目目录与会话，支持批准 / 拒绝、批量批准、按 Agent 筛选、红黄绿状态灯。
- **工作模式与审批设置**：两块设置独立保存。工作模式写入 CLI 原生配置并备份为 `.macc.bak`。审批设置决定由 MACC 人工处理、交给 CLI，或者沿用原有分流行为。
- **托管终端**：在页面里启动各 CLI（PTY 托管），看到与本地终端一致的画面（含 TUI、颜色、光标），可直接键盘输入；支持工作目录系统选择与最近缓存、缩放缩略窗（可拖动、边缘吸附、悬停展开、边框缩放）、自动贴底、右下角回到底部、`Ctrl+Shift+V` 粘贴真实文件路径。
- **审批历史**：SQLite 持久化每条审批（人工批准/拒绝、超时、自动放行），按项目 + Agent 分组，支持搜索、分页与详情查看。
- **会话日志**：读取各 CLI 落盘的会话 JSONL，按会话展示最近的对话/工具记录。
- **移动端**：响应式布局，320–390px 下不溢出。

## 支持的工具与接入状态

| Agent | 审批事件接入 | 权限模式设置 | 备注 |
| --- | --- | --- | --- |
| CodeBuddy | ✅ Hooks | ✅ `settings.json` | 全链路可用 |
| Grok | ✅ Hooks | ✅ `config.toml` | 原生 Hook 位于 `~/.grok/hooks/` |
| OpenCode | ✅ 全局插件 | ✅ `opencode.json` | 审批插件已端到端实测 |
| Claude Code | ✅ Hooks（事件可达） | ✅ `settings.json` | 订阅到期时无法触发工具审批，机制正常 |
| Codex | ⚠️ 待 app-server | ✅ `config.toml` | 权限可设；审批事件需 app-server 接入 |
| Trae | ❌ | ❌ | GUI IDE，无 CLI 接口，已移除 |

各 CLI 的原生设置

| Agent | 工作模式 | 独立原生审批字段 |
| --- | --- | --- |
| Codex | `sandbox_mode`（`read-only`、`workspace-write`、`danger-full-access`） | `approval_policy` |
| Claude Code / CodeBuddy | `default`、`auto`、`acceptEdits`、`plan`、`dontAsk`、`bypassPermissions` | 与会话模式联动 |
| OpenCode | `default_agent`（`build`、`plan`） | `permission` |
| Grok | `ui.permission_mode`（`ask`、`auto`、`always-approve`） | 与会话模式联动 |

CLI 配置供新会话读取。MACC 审批分工对新收到的 Hook 请求即时生效。

## 跨平台支持

| 能力 | Linux | macOS | Windows |
| --- | --- | --- | --- |
| 配置目录 | `~/.config/macc` | `~/Library/Application Support/macc` | `%APPDATA%\macc` |
| 系统目录选择 | zenity / kdialog | osascript | tkinter |
| 剪贴板（文本/文件/图片） | xclip | pbpaste / osascript | PowerShell `Get-Clipboard` |
| 托管终端（PTY） | 标准 pty | 标准 pty | pywinpty（ConPTY）；未安装时回退管道文本 |

Windows 的终端建议安装 `pywinpty`（已在 `pyproject.toml` 中作为 `sys_platform == 'win32'` 条件依赖，`uv sync` 会自动安装）。未安装时服务仍可运行，但终端为纯文本模式（无 TUI/尺寸自适应）。

## 快速开始

环境：Python 3.11+（推荐 [uv](https://docs.astral.sh/uv/) 或 pip）。支持 Linux / macOS / Windows。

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

#### Grok 独立 Hook

在 Grok 的 `~/.grok/config.toml` 中设置以下选项。如果已有 `[compat.claude]` 段，只更新其中的 `hooks`。

```toml
[compat.claude]
hooks = false
```

运行 `uv run python scripts/install-hooks.py install --agent grok`，将 MACC hook 装到 `~/.grok/hooks/macc.json`。设置了 `GROK_HOME` 时，这两个路径都以它为根目录。用 `grok inspect` 检查 hook 来源。Grok 的原生权限规则仍会在 MACC 批准后生效。

运行 `uv run python scripts/install-hooks.py uninstall --agent grok` 可移除 Grok 的 MACC hook。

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

## 打包与部署

### 已构建产物（Linux）

| 产物 | 路径 | 说明 |
| --- | --- | --- |
| Docker 镜像 | `macc:latest`（约 275MB） | 页面 200、健康检查 healthy、权限 API 已实测 |
| Linux 可执行目录 | `dist/MACC/`（约 69MB） | 运行 `./dist/MACC/MACC`，自动打开浏览器 |
| Debian 安装包 | `dist/macc_0.1.0_amd64.deb`（约 23MB） | `sudo dpkg -i` 后执行 `macc` |
| Linux 压缩包 | `dist/macc-linux-amd64-0.1.0.tar.gz`（约 27MB） | 解压后运行 `./MACC` |

> `dist/` 与 PyInstaller 的 `build/` 已在 `.gitignore` 中，产物不随仓库发布；按下面命令在本机构建。


### Docker

```bash
docker compose -f compose.yaml up --build
# 或
docker build -t macc .
docker run -d --name macc -p 8700:8700 -v macc-config:/root/.config/macc -v "$PWD/data:/app/data" macc
```

- 访问 `http://<host-ip>:8700/?token=<token>`；令牌在首次启动的容器日志中输出（`docker logs macc`），也可用 `MACC_TOKEN` 固定。
- 镜像内**不包含** Codex / Claude / CodeBuddy / OpenCode 的 CLI，因此「托管终端」不可用；审批队列、历史、页面与接口可用。
- 若要让主机 CLI 的 hook 指向容器，请使用容器映射地址与令牌；容器和 CLI 同网络时最省事。

### Linux 安装包

```bash
bash packaging/build/build-linux.sh
sudo dpkg -i dist/macc_0.1.0_amd64.deb
macc
```

- 产物：`dist/MACC/`（onedir）、`dist/macc_0.1.0_amd64.deb`、`dist/macc-linux-amd64-0.1.0.tar.gz`。
- 也可解压 tar 后直接运行 `./MACC`（会自动打开浏览器）。
- 配置写在 `~/.config/macc`，历史库在 `data/macc.sqlite3`。

### Windows / macOS

PyInstaller 不能交叉编译，需在对应系统执行：

- Windows：`powershell -ExecutionPolicy Bypass -File packaging\build\build-windows.ps1` → `dist\MACC\MACC.exe`；可再用 Inno Setup / NSIS 做安装包。
- macOS：`bash packaging/build/build-macos.sh` → `dist/MACC.app`；可用 `hdiutil` 生成 dmg。

macOS 首次运行可能需要在「隐私与安全性」中允许。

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
