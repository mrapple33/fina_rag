<script setup lang="ts">
/** 节点执行进度展示。导入流程与检索流程共用。 */

import type { FlowNode } from '@/types/flow'

defineProps<{ nodes: FlowNode[] }>()

const STATUS_TEXT: Record<FlowNode['status'], string> = {
  pending: '等待',
  running: '执行中',
  done: '完成',
  failed: '失败',
}
</script>

<template>
  <div class="flow">
    <template v-for="(node, index) in nodes" :key="node.name">
      <div class="step">
        <div class="pill" :class="node.status" :title="node.error || STATUS_TEXT[node.status]">
          <span class="dot" />
          <span class="label">{{ node.label }}</span>
          <span v-if="node.elapsed !== undefined && node.status === 'done'" class="elapsed">
            {{ node.elapsed.toFixed(2) }}s
          </span>
        </div>
        <span v-if="index < nodes.length - 1" class="arrow" :class="{ lit: node.status === 'done' }">
          →
        </span>
      </div>
    </template>

    <div v-if="nodes.length === 0" class="empty">等待流程启动…</div>
  </div>
</template>

<style scoped>
/* 节点条做成刻度尺：方形节点 + 发丝线连接，不做圆角药丸 */
.flow {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  row-gap: 8px;
}

.step {
  display: flex;
  align-items: center;
}

.pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 3px 0;
  font-size: var(--t-sm);
  line-height: 1.5;
  color: var(--ink-3);
  transition: color 0.2s;
}

.dot {
  width: 7px;
  height: 7px;
  border: 1.5px solid currentColor;
  flex-shrink: 0;
}

.pill.running {
  color: var(--pine);
  font-weight: 600;
}

.pill.running .dot {
  background: var(--pine);
  animation: pulse 1s ease-in-out infinite;
}

.pill.done {
  color: var(--ink);
}

.pill.done .dot {
  border-color: var(--brass);
  background: var(--brass);
}

.pill.failed {
  color: var(--brick);
}

.pill.failed .dot {
  border-color: var(--brick);
  background: var(--brick);
}

.elapsed {
  font-size: var(--t-xs);
  color: var(--ink-3);
  font-variant-numeric: tabular-nums;
}

/* 模板里的箭头字符用 font-size 隐去，改画一条发丝线。
   画短一点：节点条换行时行尾会留下一截悬空短线，短了就不显眼 */
.arrow {
  width: 10px;
  height: 1px;
  margin: 0 6px;
  background: var(--rule);
  color: transparent;
  font-size: 0;
  overflow: hidden;
}

.arrow.lit {
  background: var(--brass);
}

.empty {
  font-size: var(--t-sm);
  color: var(--ink-3);
}

@keyframes pulse {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.3;
  }
}
</style>
