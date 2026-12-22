<script setup lang="ts">
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { UploadRequestOptions } from 'element-plus'
import {
  ArrowDown,
  Document,
  Hide,
  View,
  UploadFilled,
  FolderOpened,
} from '@element-plus/icons-vue'
import SkylineArt from '@/components/SkylineArt.vue'

import NodeFlow from '@/components/NodeFlow.vue'
import { ingestApi, type NodeEvent, type TaskInfo } from '@/api/ingest'
import { ApiError } from '@/api/client'
import { parseData, readSSE } from '@/api/sse'
import { useAuthStore } from '@/stores/auth'

interface TaskView extends TaskInfo {
  nodes: NodeEvent[]
  expanded: boolean
  subscribed: boolean
  streamError: boolean
}

const ACCEPT = '.docx,.doc,.md,.pdf'
const PAGE = 20
const preference = 'fina_rag_hide_flows:' + useAuthStore().user?.user_id
const hidden = ref(localStorage.getItem(preference) === '1')
const tasks = ref<TaskView[]>([])
const uploading = ref(0)
const loading = ref(false)
const more = ref(false)
const loadError = ref('')
const controller = new AbortController()
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
})

function toggleFlows() {
  hidden.value = !hidden.value
  localStorage.setItem(preference, hidden.value ? '1' : '0')
}

function toggleTask(task: TaskView) {
  task.expanded = !task.expanded
  if (task.expanded && !task.nodes.length) void subscribe(task)
}

function toView(info: TaskInfo): TaskView {
  return reactive<TaskView>({
    ...info,
    nodes: [],
    expanded: info.status === 'running',
    subscribed: false,
    streamError: false,
  })
}

async function subscribe(task: TaskView) {
  if (task.subscribed || controller.signal.aborted) return
  task.subscribed = true
  task.streamError = false
  let terminal = false
  try {
    const response = await ingestApi.events(task.task_id, controller.signal)
    for await (const message of readSSE(response)) {
      if (message.event === 'node') {
        const node = parseData<NodeEvent>(message)
        const index = task.nodes.findIndex((n) => n.name === node.name)
        if (index < 0) task.nodes.push(node)
        else task.nodes[index] = node
      } else if (message.event === 'error') {
        task.status = 'failed'
        task.error = parseData<{ message: string }>(message).message
        terminal = true
      } else if (message.event === 'done') {
        task.stored_count = parseData<{ stored_count: number }>(message).stored_count
        task.status = 'completed'
        terminal = true
      }
    }
  } catch {
    // 订阅断线与实际导入失败分开处理。
  } finally {
    task.subscribed = false
    task.streamError = !terminal && !controller.signal.aborted
  }
}

async function handleUpload(options: UploadRequestOptions): Promise<void> {
  uploading.value++
  try {
    const created = await ingestApi.upload(options.file)
    if (tasks.value.some((t) => t.task_id === created.task_id)) return
    const task = toView({
      ...created,
      created_at: new Date().toISOString(),
      status: 'running',
      stored_count: 0,
      error: null,
    })
    tasks.value.unshift(task)
    void subscribe(task)
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '上传失败')
  } finally {
    uploading.value--
  }
}

async function loadTasks() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    const list = await ingestApi.listTasks(PAGE + 1, tasks.value.length)
    more.value = list.length > PAGE
    const known = new Set(tasks.value.map((t) => t.task_id))
    for (const info of list.slice(0, PAGE)) {
      if (known.has(info.task_id)) continue
      const task = toView(info)
      tasks.value.push(task)
      if (task.status === 'running') void subscribe(task)
    }
  } catch (error) {
    loadError.value = error instanceof ApiError ? error.message : '导入历史加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(loadTasks)
onUnmounted(() => controller.abort())
</script>

<template>
  <div class="import-page">
    <h1>文档导入</h1>
    <el-upload
      drag
      multiple
      :accept="ACCEPT"
      :show-file-list="false"
      :http-request="handleUpload"
      :disabled="uploading > 0"
      class="uploader"
    >
      <div class="banner">
        <SkylineArt class="city" preserveAspectRatio="none" />
        <div class="drop">
          <h2>将文档拖放至此</h2>
          <p>支持 PDF、Word 和 Markdown，单个文件不超过 50 MB</p>
          <span class="choose">
            <el-icon :size="18"><UploadFilled /></el-icon>
            {{ uploading ? '正在上传…' : '选择文件' }}
          </span>
        </div>
      </div>
    </el-upload>

    <section class="history" aria-label="导入记录">
      <div class="history-head">
        <h2>导入记录</h2>
        <button class="text-button toggle" :aria-pressed="hidden" @click="toggleFlows">
          <el-icon :size="16"><View v-if="hidden" /><Hide v-else /></el-icon>
          {{ hidden ? '显示流程' : '隐藏流程' }}
        </button>
      </div>
      <div v-if="tasks.length" class="grid columns" :class="{ hidden }" aria-hidden="true">
        <span>文件名称</span><span>导入时间</span><span>状态</span>
        <span class="count">入库块数</span><span v-if="!hidden" class="action">流程详情</span>
      </div>
      <article v-for="task in tasks" :key="task.task_id">
        <div class="grid row" :class="{ hidden }">
          <div class="file">
            <el-icon :size="20"><Document /></el-icon>
            <span :title="task.file_name">{{ task.file_name }}</span>
          </div>
          <time :datetime="task.created_at">{{
            dateFormat.format(new Date(task.created_at))
          }}</time>
          <span :class="['status', task.status]">
            {{
              task.status === 'completed' ? '已完成' : task.status === 'failed' ? '失败' : '导入中'
            }}
          </span>
          <span class="count"
            >{{ task.status === 'completed' ? task.stored_count : '—' }}<small> 块</small></span
          >
          <button
            v-if="!hidden"
            class="text-button action"
            :aria-expanded="task.expanded"
            @click="toggleTask(task)"
          >
            {{ task.expanded ? '收起' : '查看流程' }}
            <el-icon><ArrowDown /></el-icon>
          </button>
        </div>
        <div v-if="!hidden && task.expanded" class="details">
          <NodeFlow v-if="task.nodes.length || task.subscribed" :nodes="task.nodes" />
          <span v-else-if="!task.streamError">没有可回放的节点</span>
          <p
            v-if="task.nodes.some((n) => n.name === 'graph_store' && n.status === 'failed')"
            class="error"
          >
            向量已入库，图谱写入失败。可按任务编号 {{ task.task_id }} 回填。
          </p>
        </div>
        <p v-if="task.error" class="error">{{ task.error }}</p>
        <p v-if="task.streamError" class="error">
          进度连接中断 <button class="text-button" @click="subscribe(task)">重新连接</button>
        </p>
      </article>
      <div v-if="!tasks.length && !loading && !loadError" class="empty">
        <el-icon :size="34"><FolderOpened /></el-icon>
        <p>暂无导入记录</p>
        <span>上传文档后，可在此查看处理进度和入库结果。</span>
      </div>
      <div v-if="loading || more || loadError" class="footer">
        <p v-if="loadError" class="error">{{ loadError }}</p>
        <button class="text-button" :disabled="loading" @click="loadTasks">
          {{ loading ? '正在加载…' : loadError ? '重新加载' : '加载更多' }}
        </button>
      </div>
    </section>
  </div>
</template>
<style scoped>
.import-page {
  max-width: 1120px;
  margin: auto;
  padding: 38px 36px 64px;
}
h1 {
  margin-bottom: 22px;
}
.uploader :deep(.el-upload-dragger) {
  padding: 0;
  border: 0;
  border-radius: 16px;
  background: var(--navy);
  text-align: left;
}
.uploader :deep(.el-upload:focus-visible) {
  border-radius: 16px;
  outline: 3px solid var(--teal);
}
.uploader :deep(.is-dragover .banner) {
  box-shadow: inset 0 0 0 3px var(--gold);
}
.banner {
  overflow: hidden;
  position: relative;
  border-radius: 16px;
  color: white;
  background: linear-gradient(115deg, var(--navy), #103646 66%);
}
.city {
  position: absolute;
  width: 54%;
  height: 104%;
  bottom: -9%;
  right: 0;
  color: var(--gold);
  opacity: 0.92;
}
.drop {
  position: relative;
  padding: 34px 40px;
}
.drop h2 {
  font-size: 23px;
  letter-spacing: 0.03em;
}
.drop p {
  color: #c2d4d9;
  margin: 7px 0 23px;
  font-size: 13px;
}
.choose {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  font-weight: 600;
  padding: 9px 23px;
  background: var(--gold);
  color: var(--navy);
  border-radius: 8px;
  transition: background 0.15s;
}
.banner:hover .choose {
  background: #f6dba7;
}
.history {
  background: white;
  border: 1px solid var(--line);
  border-radius: 15px;
  margin-top: 28px;
}
.history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 20px 28px;
}
.history h2 {
  font-size: 18px;
}
.toggle {
  padding: 6px 12px;
  border: 1px solid var(--line);
  border-radius: 7px;
  color: var(--ink);
}
.toggle:hover {
  background: var(--paper);
}
.grid {
  display: grid;
  align-items: center;
  column-gap: 16px;
  padding: 0 28px;
  grid-template-columns: minmax(0, 1fr) 165px 95px 82px 100px;
}
.grid.hidden {
  grid-template-columns: minmax(0, 1fr) 165px 95px 82px;
}
.columns {
  background: #f7f9fa;
  color: var(--muted);
  font-size: 13px;
  height: 42px;
}
article + article {
  border-top: 1px solid #eaf0f3;
}
.row {
  min-height: 67px;
  padding-block: 14px;
}
.file {
  display: flex;
  align-items: center;
  gap: 12px;
  font-weight: 500;
  min-width: 0;
}
.file span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.file .el-icon {
  color: var(--teal);
  flex: none;
}
time {
  color: var(--muted);
  font-size: 13px;
}
.status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #8c601c;
  font-size: 13px;
}
.status::before {
  content: '';
  width: 7px;
  height: 7px;
  background: currentColor;
  border-radius: 50%;
}
.completed {
  color: var(--teal);
}
.failed {
  color: var(--red);
}
.count,
.action {
  justify-self: end;
}
.count small {
  display: none;
}
.action[aria-expanded='true'] .el-icon {
  transform: rotate(180deg);
}
.details {
  margin: 0 28px 18px;
  padding: 16px 18px;
  background: var(--paper);
  border-radius: 10px;
}
.error {
  color: var(--red);
  font-size: 13px;
  margin: 0 28px 16px;
  overflow-wrap: anywhere;
}
.footer,
.empty {
  text-align: center;
  color: var(--muted);
}
.footer {
  padding: 16px;
  border-top: 1px solid var(--line);
}
.empty {
  border-top: 1px solid var(--line);
  padding: 44px 20px 54px;
  font-size: 13px;
}
.empty .el-icon {
  color: #799794;
}
.empty p {
  font-size: 16px;
  margin: 10px auto 4px;
  color: var(--ink);
}
@media (max-width: 900px) {
  .city {
    right: -7%;
    bottom: -8%;
    height: 92%;
  }
  .grid,
  .grid.hidden {
    grid-template-columns: minmax(0, 1fr) 140px 64px 60px 78px;
    padding-inline: 20px;
  }
  .grid.hidden {
    grid-template-columns: minmax(0, 1fr) 140px 64px 60px;
  }
  .import-page {
    padding: 28px 22px 40px;
  }
}
@media (max-width: 720px) {
  .import-page {
    padding: 22px 16px 36px;
  }
  h1 {
    margin-bottom: 16px;
  }
  .drop {
    padding: 24px;
  }
  .drop h2 {
    font-size: 20px;
  }
  .drop p {
    max-width: 230px;
  }
  .city {
    opacity: 0.72;
    bottom: -3%;
    width: 60%;
    height: auto;
    right: -8%;
  }
  .history {
    margin-top: 18px;
  }
  .history-head {
    padding: 16px;
    border-bottom: 1px solid var(--line);
  }
  .columns {
    display: none;
  }
  .row,
  .row.hidden {
    grid-template-columns: minmax(0, 1fr) auto auto;
    gap: 12px;
    padding: 16px;
  }
  .file {
    grid-column: 1/3;
    gap: 6px;
  }
  .status {
    grid-row: 1;
    grid-column: 3;
    justify-self: end;
  }
  time,
  .count {
    font-size: 12px;
  }
  .count small {
    display: inline;
    font-size: inherit;
  }
  .hidden .count {
    grid-column: 3;
  }
  .details,
  .error {
    margin: 0 16px 16px;
  }
}
</style>
