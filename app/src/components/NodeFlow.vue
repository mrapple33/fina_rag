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
.flow {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 4px;
}

.step {
  display: flex;
  align-items: center;
  gap: 4px;
}

.pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border-radius: 16px;
  font-size: 13px;
  border: 1px solid #e4e7ed;
  background: #fff;
  color: #909399;
  transition:
    background 0.2s,
    border-color 0.2s,
    color 0.2s;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: currentColor;
  flex-shrink: 0;
}

.pill.running {
  border-color: #409eff;
  background: #ecf5ff;
  color: #409eff;
}

.pill.running .dot {
  animation: pulse 1s ease-in-out infinite;
}

.pill.done {
  border-color: #b3e19d;
  background: #f0f9eb;
  color: #67c23a;
}

.pill.failed {
  border-color: #fab6b6;
  background: #fef0f0;
  color: #f56c6c;
}

.elapsed {
  font-size: 11px;
  opacity: 0.75;
}

.arrow {
  color: #dcdfe6;
  font-size: 13px;
}

.arrow.lit {
  color: #67c23a;
}

.empty {
  font-size: 13px;
  color: #c0c4cc;
}

@keyframes pulse {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.35;
    transform: scale(0.75);
  }
}
</style>
