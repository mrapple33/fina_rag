<script setup lang="ts">
import { Check, Close, Loading } from '@element-plus/icons-vue'
import type { FlowNode } from '@/types/flow'

defineProps<{ nodes: FlowNode[] }>()
const statusText = { pending: '等待', running: '执行中', done: '完成', failed: '失败' }
</script>

<template>
  <ol v-if="nodes.length" class="flow">
    <li v-for="node in nodes" :key="node.name" :class="node.status" :title="node.error">
      <span class="indicator" role="img" :aria-label="statusText[node.status]">
        <el-icon v-if="node.status === 'done'"><Check /></el-icon>
        <el-icon v-else-if="node.status === 'failed'"><Close /></el-icon>
        <el-icon v-else-if="node.status === 'running'" class="is-loading"><Loading /></el-icon>
      </span>
      <span>{{ node.label }}</span>
      <small v-if="node.elapsed !== undefined">{{ node.elapsed.toFixed(2) }} s</small>
      <small v-else>{{ statusText[node.status] }}</small>
    </li>
  </ol>
  <p v-else>等待流程启动…</p>
</template>

<style scoped>
.flow {
  display: flex;
  flex-wrap: wrap;
  gap: 18px 24px;
  padding: 0;
  margin: 0;
  list-style: none;
  color: var(--ink);
  font-size: 13px;
}
li {
  display: grid;
  grid-template-columns: 18px auto;
  gap: 0 7px;
  align-items: center;
}
.indicator {
  display: grid;
  place-items: center;
  width: 17px;
  height: 17px;
  border-radius: 50%;
  font-size: 12px;
  background: #e1e9ed;
}
.done .indicator {
  color: white;
  background: var(--teal);
}
.failed .indicator {
  color: white;
  background: var(--red);
}
.running .indicator {
  color: #926323;
  background: #ffedc8;
}
small {
  grid-column: 2;
}
p,
small {
  color: var(--muted);
  font-size: 12px;
}
.failed,
.failed small {
  color: var(--red);
}
@media (max-width: 600px) {
  .flow {
    display: grid;
    gap: 12px;
  }
  li {
    grid-template-columns: 18px 1fr auto;
  }
  small {
    grid-column: 3;
  }
}
</style>
