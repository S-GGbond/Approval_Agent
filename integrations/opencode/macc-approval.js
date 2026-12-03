// MACC 审批插件（OpenCode 全局插件）
// 在每次工具执行前询问本地 MACC Hook Bridge；被拒绝时抛错阻断该工具调用。
// 依赖 ~/.config/macc/bridge.json（由 MACC 服务启动时写入，含 base 与 token）。
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

function loadBridge() {
  if (process.env.MACC_BRIDGE && process.env.MACC_TOKEN) {
    return { base: process.env.MACC_BRIDGE, token: process.env.MACC_TOKEN };
  }
  const file = path.join(os.homedir(), ".config", "macc", "bridge.json");
  try {
    const data = JSON.parse(fs.readFileSync(file, "utf8"));
    if (data && data.base && data.token) return data;
  } catch (error) {
    // 未配置时放行，避免 MACC 未启动时把所有工具调用挡住
  }
  return null;
}

async function requestApproval(input, output) {
  const bridge = loadBridge();
  if (!bridge) return;
  const body = {
    tool_name: input && input.tool ? input.tool : "unknown",
    tool_input: (output && output.args) || {},
    session_id: (input && input.sessionID) || "",
    cwd: process.cwd(),
    hook_event_name: "PreToolUse",
  };
  let decision = "allow";
  try {
    const response = await fetch(`${bridge.base}/api/hooks/opencode/PreToolUse`, {
      method: "POST",
      headers: { "content-type": "application/json", "x-hook-token": bridge.token },
      body: JSON.stringify(body),
    });
    const data = await response.json();
    const hookOutput = data && data.hookSpecificOutput ? data.hookSpecificOutput : {};
    decision = hookOutput.permissionDecision || "deny";
  } catch (error) {
    // Bridge 不可达：放行，交由 OpenCode 自身权限流程处理
    return;
  }
  if (decision !== "allow") {
    throw new Error(`MACC 已拒绝该工具调用：${body.tool_name}`);
  }
}

function buildHooks() {
  return {
    "tool.execute.before": async (input, output) => requestApproval(input, output),
  };
}

export default {
  id: "macc-approval",
  async setup() {
    return buildHooks();
  },
  async server() {
    return buildHooks();
  },
};