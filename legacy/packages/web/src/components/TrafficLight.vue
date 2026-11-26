<script setup>
import { computed } from 'vue';
import { state } from '../store.js';

const light = computed(() => {
  if (state.pending.length > 0) return 'yellow';
  const recent = state.history.slice(0, 10);
  const hasBad = recent.some((h) => ['denied', 'timeout', 'error'].includes(h.status)
    && Date.now() - (h.resolvedAt || 0) < 5 * 60 * 1000);
  if (hasBad || !state.connected) return 'red';
  return 'green';
});

const label = computed(() => ({
  green: '空闲 · 一切正常',
  yellow: `${state.pending.length} 条审批等待处理`,
  red: state.connected ? '近期有拒绝/超时，请检查' : '与服务端断开连接',
}[light.value]));
</script>

<template>
  <div class="traffic" :class="light">
    <div class="lamps">
      <span class="lamp red" :class="{ on: light === 'red' }"></span>
      <span class="lamp yellow" :class="{ on: light === 'yellow' }"></span>
      <span class="lamp green" :class="{ on: light === 'green' }"></span>
    </div>
    <div class="traffic-label">{{ label }}</div>
  </div>
</template>

<style scoped>
.traffic {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 14px 18px;
  background: #020617;
  border: 1px solid var(--border);
  border-radius: 12px;
  margin-bottom: 16px;
}
.lamps { display: flex; gap: 10px; }
.lamp {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: #1e293b;
  border: 2px solid #334155;
  transition: all .2s;
}
.lamp.red.on { background: #ef4444; box-shadow: 0 0 18px 4px rgba(239,68,68,.7); border-color: #ef4444; }
.lamp.green.on { background: #22c55e; box-shadow: 0 0 18px 4px rgba(34,197,94,.7); border-color: #22c55e; }
.lamp.yellow.on {
  background: #f59e0b;
  border-color: #f59e0b;
  box-shadow: 0 0 18px 4px rgba(245,158,11,.7);
  animation: blink .8s infinite;
}
@keyframes blink { 50% { opacity: .25; box-shadow: none; } }
.traffic-label { font-size: 15px; font-weight: 600; }
.traffic.red { border-color: #ef4444; }
.traffic.yellow { border-color: #f59e0b; }
.traffic.green { border-color: #22c55e; }
@media (max-width: 768px) {
  .lamp { width: 28px; height: 28px; }
  .traffic-label { font-size: 14px; }
}
</style>