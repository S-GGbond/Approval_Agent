import { test } from 'node:test';
import assert from 'node:assert/strict';
import { detectApproval, stripAnsi, keysFor } from '../src/patterns.js';

test('stripAnsi removes escape sequences', () => {
  assert.equal(stripAnsi('\x1b[32mhello\x1b[0m world'), 'hello world');
});

test('detects claude-code approval prompt', () => {
  const text = 'Bash command: rm -rf /tmp/x\nDo you want to proceed?\n1. Yes\n2. No';
  const hit = detectApproval('claude-code', text);
  assert.ok(hit);
  assert.equal(hit.tool, 'claude-code');
});

test('detects codex approval prompt', () => {
  const text = 'Allow command execution? [y/N] ';
  const hit = detectApproval('codex', text);
  assert.ok(hit);
});

test('detects opencode permission prompt', () => {
  const text = 'Permission required\nallow once (a) / allow always / reject (r)';
  const hit = detectApproval(null, text);
  assert.ok(hit);
  assert.equal(hit.tool, 'opencode');
});

test('generic y/n prompt detected', () => {
  const hit = detectApproval('unknown-tool', 'continue? (y/n) ');
  assert.ok(hit);
  assert.equal(hit.tool, 'generic');
});

test('no false positive on normal output', () => {
  const hit = detectApproval('claude-code', 'compiling main.ts ... done in 1.2s');
  assert.equal(hit, null);
});

test('keysFor returns allow/deny keys', () => {
  assert.equal(keysFor('claude-code', 'allow'), '1');
  assert.equal(keysFor('claude-code', 'deny'), '2');
  assert.equal(keysFor('opencode', 'allow'), 'a');
});