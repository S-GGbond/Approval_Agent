import { spawn } from 'node:child_process';
import { detectApproval, keysFor } from './patterns.js';

export async function wrapCommand(client, { tool, command, args = [] }) {
  let pty;
  try {
    pty = await import('node-pty');
  } catch {
    console.error('[wrap] node-pty unavailable, falling back to plain spawn');
    return plainSpawn(command, args);
  }

  const child = pty.spawn(command, args, {
    name: 'xterm-256color',
    cols: process.stdout.columns || 120,
    rows: process.stdout.rows || 40,
    cwd: process.cwd(),
    env: process.env,
  });

  let buffer = '';
  let inflight = false;

  child.onData((data) => {
    process.stdout.write(data);
    buffer += data;
    if (buffer.length > 20000) buffer = buffer.slice(-10000);
    if (!inflight) {
      const hit = detectApproval(tool, buffer);
      if (hit) {
        inflight = true;
        client.requestApproval({
          tool: hit.tool,
          title: hit.title,
          detail: hit.detail,
          context: { command: [command, ...args].join(' ') },
        }).then((res) => {
          const key = keysFor(hit.tool, res.decision);
          child.write(res.decision === 'timeout' ? keysFor(hit.tool, 'deny') : key);
        }).finally(() => {
          inflight = false;
          buffer = '';
        });
      }
    }
  });

  child.onExit(({ exitCode }) => process.exit(exitCode));

  if (process.stdin.isTTY) process.stdin.setRawMode(true);
  process.stdin.resume();
  process.stdin.on('data', (d) => child.write(d.toString()));
  process.stdout.on('resize', () => {
    child.resize(process.stdout.columns, process.stdout.rows);
  });
}

function plainSpawn(command, args) {

  const child = spawn(command, args, { stdio: 'inherit' });
  child.on('exit', (code) => process.exit(code ?? 0));
}