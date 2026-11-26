import http from 'node:http';
import path from 'node:path';
import fs from 'node:fs';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import express from 'express';
import { WebSocketServer } from 'ws';
import { Registry } from './registry.js';
import { launchAgentOverSsh } from './ssh-connector.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 8600);
const TOKEN = process.env.APPROVAL_TOKEN || crypto.randomBytes(4).toString('hex');

const app = express();
app.use(express.json({ limit: '2mb' }));

const registry = new Registry();

function auth(req, res, next) {
  const token = req.headers['x-token'] || req.query.token;
  if (token !== TOKEN) return res.status(401).json({ error: 'unauthorized' });
  next();
}

app.get('/api/state', auth, (req, res) => {
  res.json({
    hosts: registry.listHosts(),
    pending: registry.pendingList(),
    history: registry.history.slice(-100),
  });
});

app.post('/api/approvals/:id/respond', auth, (req, res) => {
  const { decision, reason } = req.body ?? {};
  if (!['allow', 'deny', 'always'].includes(decision)) {
    return res.status(400).json({ error: 'invalid decision' });
  }
  const ok = registry.resolveApproval(req.params.id, { decision, reason }, 'user');
  res.status(ok ? 200 : 404).json({ ok });
});

app.post('/api/ssh-launch', auth, async (req, res) => {
  try {
    const { host, port, username, password, privateKey } = req.body ?? {};
    const proto = req.secure ? 'wss' : 'ws';
    const serverUrl = `${proto}://${req.get('host')}/ws/agent`;
    const result = await launchAgentOverSsh({
      host, port, username, password, privateKey, serverUrl, token: TOKEN,
    });
    res.json(result);
  } catch (err) {
    res.status(500).json({ error: String(err.message || err) });
  }
});

const webDist = path.resolve(__dirname, '../../web/dist');
if (fs.existsSync(webDist)) {
  app.use(express.static(webDist));
  app.get(/^(?!\/api|\/ws).*/, (req, res) => res.sendFile(path.join(webDist, 'index.html')));
}

const server = http.createServer(app);
const wss = new WebSocketServer({ noServer: true });

server.on('upgrade', (req, socket, head) => {
  const url = new URL(req.url, 'http://localhost');
  const token = url.searchParams.get('token');
  if (token !== TOKEN) {
    socket.write('HTTP/1.1 401 Unauthorized\r\n\r\n');
    socket.destroy();
    return;
  }
  if (url.pathname === '/ws/agent' || url.pathname === '/ws/web') {
    wss.handleUpgrade(req, socket, head, (ws) => {
      ws.clientKind = url.pathname === '/ws/agent' ? 'agent' : 'browser';
      wss.emit('connection', ws, req);
    });
  } else {
    socket.destroy();
  }
});

wss.on('connection', (ws) => {
  if (ws.clientKind === 'agent') {
    let agentId = null;
    ws.on('message', (raw) => {
      let msg;
      try { msg = JSON.parse(raw); } catch { return; }
      if (msg.type === 'register') {
        agentId = msg.id || crypto.randomUUID();
        registry.addAgent(agentId, ws, msg.meta ?? {});
        ws.send(JSON.stringify({ type: 'registered', id: agentId }));
      } else if (msg.type === 'approval_request' && agentId) {
        registry.createApproval(agentId, msg);
      }
    });
    ws.on('close', () => { if (agentId) registry.removeAgent(agentId); });
  } else {
    registry.addBrowser(ws);
    ws.send(JSON.stringify({
      type: 'state',
      hosts: registry.listHosts(),
      pending: registry.pendingList(),
      history: registry.history.slice(-100),
    }));
    ws.on('message', (raw) => {
      let msg;
      try { msg = JSON.parse(raw); } catch { return; }
      if (msg.type === 'approval_response') {
        registry.resolveApproval(msg.id, { decision: msg.decision, reason: msg.reason }, 'user');
      }
    });
    ws.on('close', () => registry.removeBrowser(ws));
  }
});

server.listen(PORT, '0.0.0.0', () => {
  console.log(`[approval-hub] listening on http://0.0.0.0:${PORT}`);
  console.log(`[approval-hub] access token: ${TOKEN}`);
  console.log(`[approval-hub] open http://<host>:${PORT}/?token=${TOKEN} on PC or mobile`);
});