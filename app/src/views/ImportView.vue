<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { UploadRequestOptions } from 'element-plus'

import NodeFlow from '@/components/NodeFlow.vue'
import type { FlowNode } from '@/types/flow'
import { ingestApi, type NodeEvent, type TaskInfo } from '@/api/ingest'
import { ApiError } from '@/api/client'
import { parseData, readSSE } from '@/api/sse'

interface TaskView {
  task_id: string
  file_name: string
  status: string
  stored_count: number
  error: string | null
  nodes: FlowNode[]
}

const ACCEPT = '.docx,.doc,.md,.pdf'

const tasks = ref<TaskView[]>([])
const uploading = ref(false)

function toView(info: TaskInfo): TaskView {
  return {
    task_id: info.task_id,
    file_name: info.file_name,
    status: info.status,
    stored_count: info.stored_count,
    error: info.error,
    nodes: [],
  }
}

function upsertNode(task: TaskView, event: NodeEvent): void {
  const existing = task.nodes.find((n) => n.name === event.name)
  if (existing) {
    existing.status = event.status
    existing.elapsed = event.elapsed
    existing.error = event.error
  } else {
    task.nodes.push({
      name: event.name,
      label: event.label,
      status: event.status,
      elapsed: event.elapsed,
      error: event.error,
    })
  }
}

async function subscribe(task: TaskView): Promise<void> {
  try {
    const response = await ingestApi.events(task.task_id)
    for await (const message of readSSE(response)) {
      if (message.event === 'node') {
        upsertNode(task, parseData<NodeEvent>(message))
      } else if (message.event === 'error') {
        const data = parseData<{ message: string }>(message)
        task.status = 'failed'
        task.error = data.message
      } else if (message.event === 'done') {
        task.stored_count = parseData<{ stored_count: number }>(message).stored_count
        task.status = 'completed'
      }
    }
  } catch (error) {
    task.status = 'failed'
    task.error = error instanceof Error ? error.message : '订阅进度失败'
  }
}

async function handleUpload(options: UploadRequestOptions): Promise<void> {
  const file = options.file
  uploading.value = true
  try {
    const created = await ingestApi.upload(file)
    // 必须用 reactive：SSE 回调里会持续修改这个对象，
    // 直接改原始对象不会触发重渲染，节点进度就不会显示。
    const task = reactive<TaskView>({
      task_id: created.task_id,
      file_name: created.file_name,
      status: 'running',
      stored_count: 0,
      error: null,
      nodes: [],
    })
    tasks.value.unshift(task)
    void subscribe(task)
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '上传失败')
  } finally {
    uploading.value = false
  }
}

onMounted(async () => {
  try {
    const list = await ingestApi.listTasks()
    tasks.value = list.map(toView)
    // SSE 端点会重放该任务已产生的全部事件，
    // 所以刷新页面后重新订阅即可恢复节点流程。遍历 tasks.value 取到的是响应式代理。
    for (const task of tasks.value) {
      void subscribe(task)
    }
  } catch {
    // 首次进入时后端可能尚未启动，忽略
  }
})
</script>

<template>
  <div class="import-page">
    <el-card shadow="never" class="uploader">
      <el-upload
        drag
        multiple
        :accept="ACCEPT"
        :show-file-list="false"
        :http-request="handleUpload"
        :disabled="uploading"
      >
        <div class="drop">
          <div class="drop-icon">📄</div>
          <div class="drop-title">将文件拖到此处，或<em>点击选择</em></div>
          <div class="drop-sub">支持 docx、doc、md、pdf，单个文件不超过 50 MB</div>
        </div>
      </el-upload>
    </el-card>

    <el-card shadow="never" class="tasks">
      <template #header>
        <div class="tasks-head">
          <span>导入任务</span>
          <el-tag v-if="tasks.length" size="small" type="info">{{ tasks.length }}</el-tag>
        </div>
      </template>

      <el-empty v-if="tasks.length === 0" description="暂无导入任务" :image-size="72" />

      <div v-for="task in tasks" :key="task.task_id" class="task">
        <div class="task-head">
          <span class="file">{{ task.file_name }}</span>
          <span v-if="task.status === 'completed'">已入库 {{ task.stored_count }} 块</span>
          <el-tag
            size="small"
            :type="task.status === 'completed' ? 'success' : task.status === 'failed' ? 'danger' : 'primary'"
          >
            {{ task.status === 'completed' ? '完成' : task.status === 'failed' ? '失败' : '执行中' }}
          </el-tag>
        </div>

        <NodeFlow :nodes="task.nodes" />

        <div v-if="task.error" class="task-error">{{ task.error }}</div>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.import-page {
  max-width: 880px;
  margin: 0 auto;
  padding: 28px 24px 48px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

/* 上传区：虚线框 + 留白，不做填充底色 */
.uploader :deep(.el-upload-dragger) {
  height: auto;
  padding: 0;
  border: 1px dashed var(--rule);
  border-radius: var(--radius);
  background: transparent;
  transition: border-color 0.15s;
}

.uploader :deep(.el-upload-dragger:hover) {
  border-color: var(--pine);
}

.drop {
  padding: 46px 24px;
}

/* 模板里的 emoji 用 font-size 隐去，改画一个文档轮廓 */
.drop-icon {
  position: relative;
  width: 24px;
  height: 30px;
  margin: 0 auto;
  border: 1.5px solid var(--ink-3);
  border-radius: 1px;
  font-size: 0;
}

.drop-icon::before,
.drop-icon::after {
  content: '';
  position: absolute;
  left: 5px;
  right: 5px;
  height: 1.5px;
  background: var(--ink-3);
}

.drop-icon::before {
  top: 9px;
}

.drop-icon::after {
  top: 15px;
  right: 11px;
}

.drop-title {
  margin-top: 16px;
  font-size: var(--t-md);
  color: var(--ink);
}

.drop-title em {
  font-style: normal;
  color: var(--pine);
  border-bottom: 1px solid currentColor;
}

.drop-sub {
  margin-top: 8px;
  font-size: var(--t-xs);
  color: var(--ink-3);
}

.tasks-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--t-base);
  font-weight: 600;
  color: var(--ink);
}

/* Element Plus 默认的空状态插画与这套克制的风格冲突，隐掉只留文字 */
.tasks :deep(.el-empty__image) {
  display: none;
}

.tasks :deep(.el-empty) {
  padding: 30px 0;
}

.tasks-head :deep(.el-tag) {
  --el-tag-bg-color: transparent;
  --el-tag-border-color: var(--rule);
  --el-tag-text-color: var(--ink-3);

  height: 20px;
  padding: 0 6px;
  font-size: var(--t-xs);
  font-weight: 400;
  font-variant-numeric: tabular-nums;
}

.task {
  padding: 16px 0;
  border-bottom: 1px solid var(--rule-soft);
}

.task:first-of-type {
  padding-top: 4px;
}

.task:last-child {
  border-bottom: none;
  padding-bottom: 4px;
}

.task-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.file {
  font-size: var(--t-base);
  font-weight: 500;
  color: var(--ink);
}

/* 完成用黄铜，失败用砖红，执行中用松绿 */
.task-head :deep(.el-tag--success) {
  --el-tag-bg-color: var(--brass-wash);
  --el-tag-border-color: #e6dabb;
  --el-tag-text-color: var(--brass);
}

.task-head :deep(.el-tag--danger) {
  --el-tag-bg-color: var(--brick-wash);
  --el-tag-border-color: #efd0ca;
  --el-tag-text-color: var(--brick);
}

.task-head :deep(.el-tag--primary) {
  --el-tag-bg-color: var(--pine-wash);
  --el-tag-border-color: #c8dad4;
  --el-tag-text-color: var(--pine);
}

.task-error {
  margin-top: 12px;
  padding: 10px 12px;
  border-left: 2px solid var(--brick);
  background: var(--brick-wash);
  font-size: var(--t-sm);
  line-height: 1.65;
  color: var(--brick);
}
</style>
