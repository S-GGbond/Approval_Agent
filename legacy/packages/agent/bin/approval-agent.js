#!/usr/bin/env node
import { Command } from 'commander';
import { AgentClient } from '../src/client.js';
import { wrapCommand } from '../src/wrapper.js';
import { startHookServer, installClaudeHook } from '../src/hook-server.js';
import { watchTmux } from '../src/tmux.js';

const program = new Command();

program
  .name('approval-agent')
  .description('Lightweight agent that forwards AI tool approval requests to approval-hub')
  .version('0.1.0');

function makeClient(cmd, capabilities) {
  const opts = cmd.optsWithGlobals();
  const server = opts.server || process.env.APPROVAL_SERVER;
  const token = opts.token || process.env.APPROVAL_TOKEN;
  if (!server || !token) {
    console.error('error: --server/--token 或环境变量 APPROVAL_SERVER/APPROVAL_TOKEN 必填');
    process.exit(1);
  }
  const client = new AgentClient({ serverUrl: server, token, capabilities });
  client.connect();
  return client;
}

program
  .command('serve')
  .description('run all local capture methods and stay connected')
  .requiredOption('--server <url>', 'approval-hub ws url, e.g. ws://192.168.1.10:8600/ws/agent')
  .requiredOption('--token <token>', 'access token')
  .option('--claude-hook', 'start claude-code hook endpoint', true)
  .option('--tmux [session]', 'also watch a tmux session')
  .action(async (opts, cmd) => {
    const client = makeClient(cmd, ['claude-hook', 'wrap', 'tmux']);
    await client.waitConnected();
    if (opts.claudeHook) startHookServer(client);
    if (opts.tmux) {
      try {
        watchTmux(client, { session: typeof opts.tmux === 'string' ? opts.tmux : null });
      } catch (err) {
        console.error('[agent] tmux watch unavailable:', err.message);
      }
    }
    console.log('[agent] running. press Ctrl+C to exit.');
  });

program
  .command('wrap')
  .description('wrap an AI CLI tool and intercept its approval prompts')
  .requiredOption('--server <url>')
  .requiredOption('--token <token>')
  .option('--tool <name>', 'tool profile: codex|claude-code|opencode|generic', 'generic')
  .argument('<command...>', 'command to run, e.g. codex or claude')
  .action(async (command, opts, cmd) => {
    const client = makeClient(cmd, ['wrap']);
    await client.waitConnected();
    const [bin, ...args] = command;
    await wrapCommand(client, { tool: opts.tool, command: bin, args });
  });

program
  .command('install-hook')
  .description('install the PreToolUse hook into ~/.claude/settings.json')
  .option('--project', 'install into ./.claude/settings.json instead of global')
  .action((opts) => {
    const p = installClaudeHook({ global: !opts.project });
    console.log(`[agent] hook installed into ${p}`);
    console.log('[agent] start the agent with `approval-agent serve` so claude can reach it');
  });

program.parse();