<script setup>
import { ref } from 'vue';

defineProps({ approval: { type: Object, required: true } });
const emit = defineEmits(['respond']);
const expanded = ref(false);
</script>

<template>
  <div class="card">
    <div class="card-head" @click="expanded = !expanded">
      <span class="tool-tag">{{ approval.tool }}</span>
      <span class="host-tag">{{ approval.host }}</span>
      <h3>{{ approval.title }}</h3>
      <time>{{ new Date(approval.createdAt).toLocaleTimeString() }}</time>
    </div>
    <pre v-if="approval.detail" class="detail" :class="{ clamp: !expanded }">{{ approval.detail }}</pre>
    <div class="actions">
      <button class="btn allow" @click="emit('respond', approval.id, 'allow')">允许</button>
      <button class="btn always" @click="emit('respond', approval.id, 'always')">始终允许</button>
      <button class="btn deny" @click="emit('respond', approval.id, 'deny')">拒绝</button>
    </div>
  </div>
</template>