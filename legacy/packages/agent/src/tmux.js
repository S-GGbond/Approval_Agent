import { spawn, execSync } from 'node:child_process';
import { detectApproval } from './patterns.js';

export function watchTmux(client, { session, tool = null }) {
  execSync('command -v tmux', { stdio: 'ignore' });

  const target = session ?? execSync('tmux display-message -p "#S"').toString().trim();
  const capture = spawn('tmux', ['pipe-pane', '-t', target, '-o', 'cat'], {
    stdio: ['ignore', 'pipe', 'inherit'],
  });

  let buffer = '';
  let inflight = false;

  capture.stdout.on('data', (chunk) => {
    buffer += chunk.toString();
    if (buffer.length > 20000) buffer = buffer.slice(-10000);
    if (inflight) return;
    const hit = detectApproval(tool, buffer);
    if (!hit) return;
    inflight = true;
    client.requestApproval({
      tool: hit.tool,
      title: `[tmux:${target}] ${hit.title}`,
      detail: hit.detail,
      context: { tmuxSession: target },
    }).then((res) => {
      const key = res.decision === 'deny' || res.decision === 'timeout' ? 'n' : 'y';
      try {
        execSync(`tmux send-keys -t ${shellQuote(target)} ${shellQuote(key)} Enter`);
      } catch (err) {
        console.error('[tmux] send-keys failed:', err.message);
      }
    }).finally(() => {
      inflight = false;
      buffer = '';
    });
  });

  console.log(`[agent] watching tmux session: ${target}`);
  return capture;
}

function shellQuote(s) {
  return `'${String(s).replace(/'/g, `'\\''`)}'`;
}