import { openStream, request } from './client'

export interface UploadResponse {
  task_id: string
  file_name: string
}

export interface TaskInfo {
  task_id: string
  file_name: string
  status: string
  stored_count: number
  created_at: string
  error: string | null
}

export type NodeStatus = 'pending' | 'running' | 'done' | 'failed'

export type { NodeEvent } from '@/types/flow'

export const ingestApi = {
  upload(file: File) {
    const form = new FormData()
    form.append('file', file)
    return request<UploadResponse>('/api/ingest/upload', { method: 'POST', body: form })
  },

  listTasks(limit = 21, offset = 0) {
    return request<TaskInfo[]>(`/api/ingest/tasks?limit=${limit}&offset=${offset}`)
  },

  getTask(taskId: string) {
    return request<TaskInfo>(`/api/ingest/tasks/${taskId}`)
  },

  /** 返回未解析的 SSE 响应，交给 readSSE 逐条读取。 */
  events(taskId: string, signal?: AbortSignal) {
    return openStream(`/api/ingest/tasks/${taskId}/events`, { signal })
  },
}
