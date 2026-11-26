# M0 技术验证报告：能力矩阵与兼容性结论

**日期：** 2026-11-25
**环境：** Linux（chen-U6），Python 3.13，本机单机闭环
**验证方式：** 真实 CLI 端到端，未使用 Mock

## 一、Agent 检测（M0-1，PASS）

| Agent | 二进制 | 版本 | 接入通道 | 可用性 |
|---|---|---|---|---|
| Codex CLI | `codex` | 0.169.1 | App Server（stdio JSON-RPC） | ✅ |
| Claude Code | `claude` | 2.1.319 | Hooks（command hook） | ⚠️ 见第三节 |
| CodeBuddy Code | `codebuddy-code` | 2.186.0 | Hooks（command hook） | ✅ |

## 二、验证结果总览

| 验证项 | 脚本 | 结果 |
|---|---|---|
| 三 Agent 安装与版本检测 | `scripts/detect-agents.py` | PASS |
| Codex App Server initialize/thread/turn JSONL 双向通信 | `scripts/probe-codex.py` | PASS |
| Codex 命令执行审批（untrusted 策略触发，accept 后继续执行至 turn/completed） | 同上 | PASS |
| 本地 Hook Bridge（FastAPI，仅 127.0.0.1，随机令牌，超时默认拒绝） | `backend/app/runtime/hook_bridge.py` | PASS |
| Claude Hooks：SessionStart/UserPromptSubmit/SessionEnd 事件捕获 | `scripts/probe-claude.py` | PASS（机制层面） |
| Claude PreToolUse 审批闭环 | 同上 | BLOCKED（模型订阅到期，见三） |
| CodeBuddy Hooks 全事件捕获（SessionStart/UserPromptSubmit/PreToolUse/PostToolUse/Notification/Stop） | `scripts/probe-codebuddy.py` | PASS |
| CodeBuddy PreToolUse 批准路径（allow → Bash 执行 → PostToolUse 含输出） | 同上 | PASS |
| CodeBuddy PreToolUse 拒绝路径（deny → 工具不执行） | 同上 | PASS |
| 多会话并行：2×CodeBuddy + 1×Codex，审批不串会话 | `scripts/probe-parallel.py` | 见下 |

### 并行隔离（M0-6）明细

- CodeBuddy 双会话：各自 DONE，审批按 `session_id` 隔离 ✅
- 并发等待峰值 max_concurrent_pending=2 ✅
- Codex 审批绑定正确 `threadId` ✅
- Codex 最终 `turn/completed`：上游流断开重连导致 421~600+ 秒波动（详见限制清单第 4 条），审批闭环本身多次验证通过

## 三、阻塞与限制清单

1. **Claude 模型不可用（外部因素）**：当前 `claude` 配置走自定义网关（glm-5-3-flash，火山引擎 CodingPlan），账号订阅已到期，API 返回 400。因此 Claude 的 PreToolUse 决策闭环无法做真实验证。Hook 配置格式与 CodeBuddy 完全一致且事件链已验证，订阅恢复后直接跑 `scripts/probe-claude.py` 即可出结果。
2. **Codex 文件修改审批（item/fileChange/requestApproval）**：协议结构已从官方 JSON Schema 确认（`accept`/`acceptForSession`/`cancel` 等决策枚举），未做真实触发验证，列入 M2。
3. **PermissionRequest 事件**：Claude/CodeBuddy 的 PermissionRequest hook 在验证场景中未触发（PreToolUse 已覆盖审批拦截点），其输出格式待真实触发后校准；桥接层已预留该事件的响应格式。
4. **Codex 上游流不稳定（外部因素）**：诊断确认 turn 期间出现 `responseStreamDisconnected`（333 秒时上游流 idle 断开，自动重连 1/5 后继续），turn 全程可达 7 分钟以上。审批闭环本身不受影响（审批于重连后正常触发并完成），但 `turn/completed` 的等待阈值必须 ≥600 秒、可配置，且平台层必须容忍上游断流重连。

## 四、关键实现结论

- **Codex 接入确认走 App Server**：`codex app-server`（stdio），initialize → thread/start → turn/start；审批为服务端请求 `item/commandExecution/requestApproval`（带 request id），回复 `{"decision":"accept"}` 即继续执行。协议 schema 可用 `codex app-server generate-json-schema` 导出。
- **Claude/CodeBuddy 接入确认走 command hook**：settings.json 的 `hooks.<Event>[].hooks[]` 配置 command 转发器（`scripts/macc-hook-forward.py`），stdin 收事件 JSON，审批类事件 stdout 返回 `hookSpecificOutput.permissionDecision`。安装/卸载工具 `scripts/install-hooks.py`（自动备份原配置，卸载只移除本项目条目）。
- **Hook Bridge 路由顺序陷阱**：FastAPI 中 `/api/hooks/decisions/{id}` 等固定路由必须先于 `/api/hooks/{agent}/{event}` 注册，否则被通配路由吞掉。
- **审批等待必须异步**：同步 HTTP 调用不能出现在 async 探针/服务路径中（会自死锁），统一 `asyncio.to_thread` 或 httpx.AsyncClient。

## 五、M0 验收核对（规划书 §21）

- [x] 检测 Codex、Claude、CodeBuddy 安装及版本
- [x] 启动 Codex App Server 并完成 JSONL 双向通信
- [x] 完成 Codex 命令审批（文件审批列入 M2）
- [x] 通过 Hooks 捕获 Claude/CodeBuddy 会话与工具事件
- [ ] Claude PermissionRequest 批准和拒绝（模型订阅到期，BLOCKED）
- [x] 完成 CodeBuddy 权限请求的真实闭环（批准 + 拒绝）
- [x] 实现本地 Hook Bridge 和超时机制
- [x] 验证多 Agent 并行运行和审批隔离
- [x] 形成各 Agent 的能力矩阵和兼容性报告（本文档）

**结论：除 Claude 因订阅到期的外部阻塞外，M0 全部通过。可以进入 M1（核心后端）。**