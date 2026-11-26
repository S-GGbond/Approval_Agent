import { EventEmitter } from 'node:events';
import crypto from 'node:crypto';

export class Registry extends EventEmitter {
  constructor({ approvalTimeoutMs = 10 * 60 * 1000 } = {}) {
    super();
    this.agents = new Map();
    this.browsers = new Set();
    this.approvals = new Map();
    this.history = [];
    this.approvalTimeoutMs = approvalTimeoutMs;
  }

  addAgent(id, ws, meta) {
    this.agents.set(id, { id, ws, meta, connectedAt: Date.now() });
    this.broadcastToBrowsers({ type: 'hosts', hosts: this.listHosts() });
  }

  removeAgent(id) {
    this.agents.delete(id);
    for (const [aid, a] of this.approvals) {
      if (a.agentId === id && a.status === 'pending') {
        this.resolveApproval(aid, { decision: 'error', reason: 'agent disconnected' }, 'system');
      }
    }
    this.broadcastToBrowsers({ type: 'hosts', hosts: this.listHosts() });
  }

  addBrowser(ws) {
    this.browsers.add(ws);
  }

  removeBrowser(ws) {
    this.browsers.delete(ws);
  }

  listHosts() {
    return [...this.agents.values()].map((a) => ({
      id: a.id,
      hostname: a.meta.hostname,
      platform: a.meta.platform,
      capabilities: a.meta.capabilities,
      connectedAt: a.connectedAt,
    }));
  }

  createApproval(agentId, payload) {
    const id = crypto.randomUUID();
    const approval = {
      id,
      agentId,
      host: this.agents.get(agentId)?.meta.hostname ?? agentId,
      tool: payload.tool ?? 'unknown',
      title: payload.title ?? '',
      detail: payload.detail ?? '',
      context: payload.context ?? {},
      options: payload.options ?? ['allow', 'deny'],
      status: 'pending',
      createdAt: Date.now(),
    };
    this.approvals.set(id, approval);
    approval.timer = setTimeout(() => {
      this.resolveApproval(id, { decision: 'timeout', reason: 'approval timed out' }, 'system');
    }, this.approvalTimeoutMs);

    this.sendToAgent(agentId, { type: 'approval_accepted', id, localId: payload.localId });
    this.broadcastToBrowsers({ type: 'approval_new', approval: this.publicView(approval) });
    return approval;
  }

  resolveApproval(id, result, by = 'user') {
    const approval = this.approvals.get(id);
    if (!approval || approval.status !== 'pending') return false;
    clearTimeout(approval.timer);
    approval.status = result.decision === 'allow' || result.decision === 'always' ? 'approved' : 'denied';
    if (result.decision === 'timeout' || result.decision === 'error') approval.status = result.decision;
    approval.decision = result.decision;
    approval.reason = result.reason;
    approval.resolvedBy = by;
    approval.resolvedAt = Date.now();

    this.sendToAgent(approval.agentId, {
      type: 'approval_response',
      id,
      decision: result.decision,
      reason: result.reason,
    });
    this.broadcastToBrowsers({ type: 'approval_update', approval: this.publicView(approval) });

    this.history.push(this.publicView(approval));
    if (this.history.length > 500) this.history.shift();
    this.approvals.delete(id);
    return true;
  }

  publicView(a) {
    const { timer, ...rest } = a;
    return rest;
  }

  pendingList() {
    return [...this.approvals.values()].filter((a) => a.status === 'pending').map((a) => this.publicView(a));
  }

  sendToAgent(agentId, msg) {
    const agent = this.agents.get(agentId);
    if (agent && agent.ws.readyState === 1) {
      agent.ws.send(JSON.stringify(msg));
      return true;
    }
    return false;
  }

  broadcastToBrowsers(msg) {
    const data = JSON.stringify(msg);
    for (const ws of this.browsers) {
      if (ws.readyState === 1) ws.send(data);
    }
  }
}