import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Registry } from '../src/registry.js';

function fakeWs() {
  return { readyState: 1, sent: [], send(d) { this.sent.push(JSON.parse(d)); } };
}

test('agent lifecycle and approval flow', () => {
  const reg = new Registry({ approvalTimeoutMs: 60000 });
  const agentWs = fakeWs();
  const browserWs = fakeWs();
  reg.addBrowser(browserWs);
  reg.addAgent('a1', agentWs, { hostname: 'host1', capabilities: ['wrap'] });

  assert.equal(reg.listHosts().length, 1);
  assert.ok(browserWs.sent.some((m) => m.type === 'hosts'));

  const approval = reg.createApproval('a1', { localId: 'l1', tool: 'claude-code', title: 't', detail: 'd' });
  assert.equal(reg.pendingList().length, 1);
  assert.ok(agentWs.sent.some((m) => m.type === 'approval_accepted' && m.id === approval.id && m.localId === 'l1'));
  assert.ok(browserWs.sent.some((m) => m.type === 'approval_new'));

  const ok = reg.resolveApproval(approval.id, { decision: 'allow' }, 'user');
  assert.equal(ok, true);
  assert.equal(reg.pendingList().length, 0);
  assert.ok(agentWs.sent.some((m) => m.type === 'approval_response' && m.decision === 'allow'));
  assert.equal(reg.history.length, 1);

  assert.equal(reg.resolveApproval(approval.id, { decision: 'deny' }), false);
});

test('agent disconnect fails pending approvals', () => {
  const reg = new Registry();
  const agentWs = fakeWs();
  reg.addAgent('a1', agentWs, { hostname: 'h' });
  reg.createApproval('a1', { localId: 'l1', tool: 'codex' });
  reg.removeAgent('a1');
  assert.equal(reg.pendingList().length, 0);
  assert.equal(reg.history[0].status, 'error');
});

test('approval timeout resolves automatically', async () => {
  const reg = new Registry({ approvalTimeoutMs: 30 });
  const agentWs = fakeWs();
  reg.addAgent('a1', agentWs, { hostname: 'h' });
  reg.createApproval('a1', { localId: 'l1', tool: 'generic' });
  await new Promise((r) => setTimeout(r, 60));
  assert.equal(reg.pendingList().length, 0);
  assert.equal(reg.history[0].status, 'timeout');
});