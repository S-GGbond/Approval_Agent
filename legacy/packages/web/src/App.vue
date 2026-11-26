<script setup>
import { computed } from 'vue';
import { state, connect, respond } from './store.js';
import ApprovalCard from './components/ApprovalCard.vue';
import TrafficLight from './components/TrafficLight.vue';

connect();

const pendingCount = computed(() => state.pending.length);

function setToken() {
  const t = prompt('请输入访问 token');
  if (t) {
    state.token = t.trim();
    localStorage.setItem('approval_token', state.token);
    connect();
  }
}
</script>

<template>
  <div class="layout">
    <header class="topbar">
      <h1>Approval Hub</h1>
      <div class="status">
        <span class="badge" :class="state.connected ? 'ok' : 'bad'">
          {{ state.connected ? '已连接' : '未连接' }}
        </span>
        <span v-if="pendingCount" class="badge alert">{{ pendingCount }} 待审批</span>
        <button class="link" @click="setToken">设置 token</button>
      </div>
    </header>

    <aside class="hosts">
      <h2>主机 ({{ state.hosts.length }})</h2>
      <ul>
        <li v-for="h in state.hosts" :key="h.id">
          <strong><span class="dot online"></span>{{ h.hostname }}</strong>
          <small>{{ h.platform }}</small>
          <small class="caps">{{ (h.capabilities || []).join(', ') }}</small>
        </li>
        <li v-if="!state.hosts.length" class="empty">暂无 agent 接入</li>
      </ul>
    </aside>

    <main class="content">
      <TrafficLight />
      <section>
        <h2>待审批</h2>
        <p v-if="!state.pending.length" class="empty">没有待处理的审批请求</p>
        <ApprovalCard
          v-for="a in state.pending"
          :key="a.id"
          :approval="a"
          @respond="respond"
        />
      </section>

      <section>
        <h2>历史</h2>
        <ul class="history">
          <li v-for="h in state.history.slice(0, 50)" :key="h.id" :class="h.status">
            <span class="tool">{{ h.tool }}</span>
            <span class="title">{{ h.title }}</span>
            <span class="meta">{{ h.host }} · {{ h.decision || h.status }} · {{ new Date(h.resolvedAt || h.createdAt).toLocaleTimeString() }}</span>
          </li>
        </ul>
      </section>
    </main>
  </div>
</template>