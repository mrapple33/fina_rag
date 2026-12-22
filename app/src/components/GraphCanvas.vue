<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'
import { Aim, Minus, Plus } from '@element-plus/icons-vue'
import type { Neighborhood } from '@/api/graph'

const props = defineProps<{ data: Neighborhood; labels: Record<string, string> }>()
const emit = defineEmits<{ select: [key: string] }>()
const zoom = ref(1)
const x = ref(0),
  y = ref(0)
const canvas = ref<SVGSVGElement>()
const compact = ref(false)
const observer = new ResizeObserver((entries) => {
  compact.value = entries[0].contentRect.width < 500
})
onMounted(() => {
  if (canvas.value) observer.observe(canvas.value)
})
onUnmounted(() => observer.disconnect())
let drag: { x: number; y: number } | undefined
function reset() {
  zoom.value = 1
  x.value = y.value = 0
}
watch(() => props.data, reset)
function panStart(e: PointerEvent) {
  if ((e.target as Element).closest('[role=button]')) return
  canvas.value?.setPointerCapture(e.pointerId)
  drag = { x: e.clientX, y: e.clientY }
}
function move(e: PointerEvent) {
  if (!drag || !canvas.value?.hasPointerCapture(e.pointerId)) return
  const factor = canvas.value.getScreenCTM()?.a || 1
  x.value += (e.clientX - drag.x) / factor
  y.value += (e.clientY - drag.y) / factor
  drag = { x: e.clientX, y: e.clientY }
}
function short(title: string, size: number) {
  return title.length > size ? title.slice(0, size - 1) + '…' : title
}

const points = computed(() => {
  const count = props.data.neighbors.length
  return props.data.neighbors.map((item, i) => {
    const angle = (2 * Math.PI * i) / count - (count === 2 ? 0 : Math.PI / 2)
    const dx = (compact.value ? 199 : 247) * Math.cos(angle),
      dy = 203 * Math.sin(angle)
    const len = Math.hypot(dx, dy)
    const start = 88 / len
    const end = 1 - (dy < -80 ? 61 : 31) / len
    return { ...item, dx, dy, start, end, num: i + 1 }
  })
})
const codes = { Domain: '域', Document: '文', Chapter: '章', Article: '条', Chunk: '块' }
</script>

<template>
  <div class="canvas">
    <svg
      ref="canvas"
      :viewBox="compact ? '-287 -266 574 564' : '-355 -265 710 552'"
      aria-label="节点关系图，选择关联节点可展开"
      @pointerdown="panStart"
      @pointermove="move"
      @lostpointercapture="drag = undefined"
    >
      <defs>
        <marker
          id="arrow"
          markerWidth="7"
          markerHeight="7"
          refX="6"
          refY="3"
          orient="auto-start-reverse"
        >
          <path d="M0,0 L6,3 L0,6" fill="#809ba5" />
        </marker>
      </defs>
      <g :transform="'translate(' + x + ' ' + y + ') scale(' + zoom + ')'">
        <ellipse
          :rx="compact ? 199 : 247"
          ry="203"
          fill="none"
          stroke="#d7e3e7"
          stroke-dasharray="3 7"
        />
        <g
          v-for="p in points"
          :key="p.num"
          class="satellite"
          tabindex="0"
          role="button"
          :aria-label="'展开' + p.node.title"
          @click="emit('select', p.node.key)"
          @keydown.enter.prevent="emit('select', p.node.key)"
          @keydown.space.prevent="emit('select', p.node.key)"
        >
          <title>{{ p.node.title }}</title>
          <line
            :x1="p.dx * p.start"
            :x2="p.dx * p.end"
            :y1="p.dy * p.start"
            :y2="p.dy * p.end"
            stroke-width="1.7"
            :stroke="p.rel === 'REFERENCES' ? '#ad7627' : '#9db5bd'"
            :stroke-dasharray="p.rel === 'NEXT' ? '6 5' : undefined"
            :marker-start="p.outgoing ? undefined : 'url(#arrow)'"
            :marker-end="p.outgoing ? 'url(#arrow)' : undefined"
          />
          <g :transform="'translate(' + p.dx + ' ' + p.dy + ')'" :class="p.node.kind">
            <circle r="26" fill="white" stroke="currentColor" stroke-width="1.7" />
            <text y="7" font-size="21" font-weight="600" fill="currentColor">
              {{ codes[p.node.kind] }}
            </text>
            <circle cx="20" cy="-19" r="11" fill="currentColor" />
            <text x="20" y="-15" font-size="12" fill="white">{{ p.num }}</text>
            <text y="51" class="name" :style="{ fontSize: compact ? '20px' : '16px' }">
              {{ short(p.node.title, compact ? 7 : 10) }}
            </text>
          </g>
        </g>
        <circle r="83" fill="#fff" stroke="#aec4cc" />
        <circle r="77" fill="var(--navy)" />
        <text fill="var(--gold)" font-size="15" y="-30">{{ labels[data.center.kind] }}</text>
        <text fill="white" font-size="18" font-weight="600" y="5">
          {{ data.center.title.slice(0, 7) }}
        </text>
        <text fill="white" font-size="18" font-weight="600" y="30">
          {{ short(data.center.title.slice(7), 7) }}
        </text>
      </g>
    </svg>
    <div class="zoom">
      <button aria-label="缩小" @click="zoom -= 0.2" :disabled="zoom < 0.7">
        <el-icon><Minus /></el-icon>
      </button>
      <button aria-label="复位" @click="reset">
        <el-icon><Aim /></el-icon>
      </button>
      <button aria-label="放大" @click="zoom += 0.2" :disabled="zoom > 2.3">
        <el-icon><Plus /></el-icon>
      </button>
    </div>
  </div>
</template>

<style scoped>
.canvas {
  position: relative;
  flex: 1;
  min-height: 340px;
  background:
    radial-gradient(#d6e2e7 0.85px, transparent 1px) center/21px 21px,
    #f6f9fa;
}
svg {
  position: absolute;
  width: 100%;
  height: 100%;
  touch-action: none;
  cursor: grab;
  text-anchor: middle;
}
svg:active {
  cursor: grabbing;
}
.satellite {
  cursor: pointer;
  outline: none;
}
.satellite:hover circle:first-child,
.satellite:focus-visible circle:first-child {
  stroke-width: 4;
  fill: #fff6e3;
}
.satellite:hover line,
.satellite:focus-visible line {
  stroke: var(--teal);
  stroke-width: 3;
}
.name {
  font-size: 16px;
  fill: var(--ink);
  stroke: #f6f9fa;
  stroke-width: 6;
  paint-order: stroke;
  font-weight: 600;
}
.Document,
.Domain {
  color: var(--navy);
}
.Chapter {
  color: #3363a0;
}
.Article {
  color: var(--teal);
}
.Chunk {
  color: #936324;
}
.zoom {
  position: absolute;
  right: 14px;
  bottom: 14px;
  display: flex;
  background: white;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.zoom button {
  width: 36px;
  height: 34px;
  font-size: 17px;
}
.zoom button:hover {
  color: var(--teal);
  background: var(--paper);
}
</style>
