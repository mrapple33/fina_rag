import { openStream, request } from './client'

export interface SessionInfo {
  session_id: string
  title: string
  created_at: string
  updated_at: string
}

export interface Citation {
  chunk_id: string | null
  title: string
  source: 'local' | 'web'
  url: string | null
  score: number
}

export interface MessageInfo {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations: Citation[]
  created_at: string
}

export type { NodeEvent } from '@/types/flow'

export const chatApi = {
  listSessions() {
    return request<SessionInfo[]>('/api/chat/sessions')
  },

  createSession(title?: string) {
    return request<SessionInfo>('/api/chat/sessions', {
      method: 'POST',
      body: JSON.stringify({ title }),
    })
  },

  deleteSession(sessionId: string) {
    return request<void>(`/api/chat/sessions/${sessionId}`, { method: 'DELETE' })
  },

  listMessages(sessionId: string) {
    return request<MessageInfo[]>(`/api/chat/sessions/${sessionId}/messages`)
  },

  /** POST 触发的 SSE 流：节点进度 + token + 引用来源。 */
  stream(sessionId: string | null, query: string) {
    return openStream('/api/chat/stream', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId, query }),
    })
  },
}
