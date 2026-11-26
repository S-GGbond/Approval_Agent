import { reactive } from 'vue';

export const state = reactive({
  connected: false,
  hosts: [],
  pending: [],
  history: [],
  token: new URLSearchParams(location.search).get('token') || localStorage.getItem('approval_token') || '',
});

if (state.token) localStorage.setItem('approval_token', state.token);

let ws = null;

export function connect() {
  if (!state.token) return;
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  ws = new WebSocket(`${proto}://${location.host}/ws/web?token=${encodeURIComponent(state.token)}`);
  ws.onopen = () => { state.connected = true; };
  ws.onclose = () => {
    state.connected = false;
    setTimeout(connect, 3000);
  };
  ws.onmessage = (e) => {
    let msg;
    try { msg = JSON.parse(e.data); } catch { return; }
    if (msg.type === 'state') {
      state.hosts = msg.hosts;
      state.pending = msg.pending;
      state.history = msg.history;
    } else if (msg.type === 'hosts') {
      state.hosts = msg.hosts;
    } else if (msg.type === 'approval_new') {
      state.pending.unshift(msg.approval);
      notify(msg.approval);
    } else if (msg.type === 'approval_update') {
      const i = state.pending.findIndex((a) => a.id === msg.approval.id);
      if (i >= 0) state.pending.splice(i, 1);
      state.history.unshift(msg.approval);
    }
  };
}

export function respond(id, decision) {
  if (ws && ws.readyState === 1) {
    ws.send(JSON.stringify({ type: 'approval_response', id, decision }));
  }
}

function notify(approval) {
  try {
    if (Notification.permission === 'granted') {
      new Notification(`${approval.host}: ${approval.title}`, { body: approval.detail?.slice(0, 120) });
    } else if (Notification.permission !== 'denied') {
      Notification.requestPermission();
    }
    const ctx = new AudioContext();
    const osc = ctx.createOscillator();
    osc.connect(ctx.destination);
    osc.frequency.value = 880;
    osc.start();
    osc.stop(ctx.currentTime + 0.15);
  } catch { /* audio/notification unavailable */ }
}