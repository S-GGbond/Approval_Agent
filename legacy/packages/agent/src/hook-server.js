import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';

const HOOK_PORT = Number(process.env.APPROVAL_HOOK_PORT || 8611);

export function startHookServer(client) {
  const server = http.createServer(async (req, res) => {
    if (req.method !== 'POST' || req.url !== '/hook') {
      res.writeHead(404).end();
      return;
    }
    let body = '';
    req.on('data', (c) => { body += c; });
    req.on('end', async () => {
      try {
        const event = JSON.parse(body || '{}');
        const toolName = event.tool_name ?? 'unknown';
        const res2 = await client.requestApproval({
          tool: 'claude-code',
          title: `Claude Code wants to use: ${toolName}`,
          detail: formatToolInput(toolName, event.tool_input),
          context: {
            sessionId: event.session_id,
            cwd: event.cwd,
            toolName,
            toolInput: event.tool_input,
          },
        });
        const decision = res2.decision === 'allow' || res2.decision === 'always' ? 'allow' : 'deny';
        const reason = res2.decision === 'timeout'
          ? 'approval timed out in approval-hub'
          : (res2.reason ?? `decided via approval-hub (${res2.decision})`);
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ decision, reason }));
      } catch (err) {
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ decision: 'deny', reason: `approval-hub error: ${err.message}` }));
      }
    });
  });
  server.listen(HOOK_PORT, '127.0.0.1', () => {
    console.log(`[agent] claude hook endpoint: http://127.0.0.1:${HOOK_PORT}/hook`);
  });
  return server;
}

export function installClaudeHook({ global: useGlobal = true } = {}) {
  const settingsPath = useGlobal
    ? path.join(os.homedir(), '.claude', 'settings.json')
    : path.join(process.cwd(), '.claude', 'settings.json');

  let settings = {};
  if (fs.existsSync(settingsPath)) {
    settings = JSON.parse(fs.readFileSync(settingsPath, 'utf8'));
  }
  settings.hooks ??= {};
  settings.hooks.PreToolUse ??= [];

  const hookCommand = `curl -s -m 570 -X POST http://127.0.0.1:${HOOK_PORT}/hook -H 'content-type: application/json' -d @-`;
  const exists = settings.hooks.PreToolUse.some((h) =>
    (h.hooks ?? []).some((x) => String(x.command).includes(`127.0.0.1:${HOOK_PORT}`)));
  if (!exists) {
    settings.hooks.PreToolUse.push({
      matcher: '',
      hooks: [{ type: 'http', url: `http://127.0.0.1:${HOOK_PORT}/hook`, timeout: 570 }],
    });
  }

  fs.mkdirSync(path.dirname(settingsPath), { recursive: true });
  fs.writeFileSync(settingsPath, JSON.stringify(settings, null, 2));
  return settingsPath;
}

function formatToolInput(toolName, input) {
  if (!input) return '';
  if (toolName === 'Bash' && input.command) return `$ ${input.command}\n${input.description ?? ''}`;
  if ((toolName === 'Edit' || toolName === 'Write' || toolName === 'MultiEdit') && input.file_path) {
    return `file: ${input.file_path}\n${input.content ?? input.new_string ?? ''}`.slice(0, 3500);
  }
  return JSON.stringify(input, null, 2).slice(0, 3500);
}