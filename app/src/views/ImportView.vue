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
  max-width: 960px;
  margin: 0 auto;
  padding: 24px 16px 40px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.drop {
  padding: 28px 0;
}

.drop-icon {
  font-size: 40px;
  line-height: 1;
}

.drop-title {
  margin-top: 12px;
  font-size: 15px;
  color: #303133;
}

.drop-title em {
  font-style: normal;
  color: #409eff;
}

.drop-sub {
  margin-top: 6px;
  font-size: 12px;
  color: #909399;
}

.tasks-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
}

.task {
  padding: 14px 0;
  border-bottom: 1px solid #f0f2f5;
}

.task:last-child {
  border-bottom: none;
}

.task-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}

.file {
  font-size: 14px;
  font-weight: 500;
  color: #303133;
}

.task-error {
  margin-top: 10px;
  padding: 8px 12px;
  border-radius: 6px;
  background: #fef0f0;
  color: #f56c6c;
  font-size: 13px;
}
</style>
