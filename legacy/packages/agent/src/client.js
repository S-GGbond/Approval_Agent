import os from 'node:os';
import crypto from 'node:crypto';
import WebSocket from 'ws';

export class AgentClient {
  constructor({ serverUrl, token, capabilities = [] }) {
    const url = new URL(serverUrl);
    url.searchParams.set('token', token);
    this.serverUrl = url.toString();
    this.capabilities = capabilities;
    this.agentId = null;
    this.pending = new Map();
    this.ws = null;
    this.connected = false;
    this.waiters = [];
  }

  connect() {
    const ws = new WebSocket(this.serverUrl);
    this.ws = ws;
    ws.on('open', () => {
      ws.send(JSON.stringify({
        type: 'register',
        meta: {
          hostname: os.hostname(),
          platform: `${os.platform()}/${os.arch()}`,
          capabilities: this.capabilities,
        },
      }));
    });
    ws.on('message', (raw) => {
      let msg;
      try { msg = JSON.parse(raw); } catch { return; }
      if (msg.type === 'registered') {
        this.agentId = msg.id;
        this.connected = true;
        console.log(`[agent] registered as ${msg.id}`);
        for (const w of this.waiters.splice(0)) w();
      } else if (msg.type === 'approval_accepted') {
        const p = this.pending.get(msg.localId);
        if (p) p.serverId = msg.id;
      } else if (msg.type === 'approval_response') {
        for (const [localId, p] of this.pending) {
          if (p.serverId === msg.id) {
            clearTimeout(p.timer);
            this.pending.delete(localId);
            p.resolve(msg);
          }
        }
      }
    });
    ws.on('close', () => {
      this.connected = false;
      console.log('[agent] disconnected, retrying in 3s');
      setTimeout(() => this.connect(), 3000);
    });
    ws.on('error', (err) => console.error('[agent] ws error:', err.message));
  }

  async waitConnected(timeoutMs = 15000) {
    if (this.connected) return;
    await new Promise((resolve, reject) => {
      const t = setTimeout(() => reject(new Error('server connect timeout')), timeoutMs);
      this.waiters.push(() => { clearTimeout(t); resolve(); });
    });
  }

  requestApproval(payload, { timeoutMs = 9 * 60 * 1000 } = {}) {
    const localId = crypto.randomUUID();
    this.ws.send(JSON.stringify({ type: 'approval_request', localId, ...payload }));
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(localId);
        resolve({ decision: 'timeout' });
      }, timeoutMs);
      this.pending.set(localId, { resolve, reject, timer, serverId: null });
    });
  }
}