<script setup lang="ts">
import { nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import NodeFlow from '@/components/NodeFlow.vue'
import type { FlowNode } from '@/types/flow'
import { chatApi, type Citation, type NodeEvent, type SessionInfo } from '@/api/chat'
import { ApiError } from '@/api/client'
import { parseData, readSSE } from '@/api/sse'

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations: Citation[]
  streaming: boolean
}

const sessions = ref<SessionInfo[]>([])
const currentSessionId = ref<string | null>(null)
const messages = ref<ChatMessage[]>([])
const flowNodes = ref<FlowNode[]>([])
const input = ref('')
const streaming = ref(false)
const scroller = ref<HTMLDivElement | null>(null)

function scrollToBottom(): void {
  void nextTick(() => {
    if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
  })
}

function upsertNode(event: NodeEvent): void {
  const existing = flowNodes.value.find((n) => n.name === event.name)
  if (existing) {
    existing.status = event.status
    existing.elapsed = event.elapsed
    existing.error = event.error
  } else {
    flowNodes.value.push({
      name: event.name,
      label: event.label,
      status: event.status,
      elapsed: event.elapsed,
      error: event.error,
    })
  }
}

async function loadMessages(sessionId: string): Promise<void> {
  const list = await chatApi.listMessages(sessionId)
  messages.value = list.map((m) => ({
    id: m.id,
    role: m.role,
    content: m.content,
    citations: m.citations ?? [],
    streaming: false,
  }))
  flowNodes.value = []
  scrollToBottom()
}

async function selectSession(sessionId: string): Promise<void> {
  if (streaming.value) return
  currentSessionId.value = sessionId
  try {
    await loadMessages(sessionId)
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '加载会话失败')
  }
}

async function createSession(): Promise<void> {
  try {
    const created = await chatApi.createSession()
    sessions.value.unshift(created)
    await selectSession(created.session_id)
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '新建会话失败')
  }
}

async function removeSession(sessionId: string): Promise<void> {
  try {
    await ElMessageBox.confirm('删除后该会话的聊天记录将无法恢复，确定删除？', '删除会话', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }

  try {
    await chatApi.deleteSession(sessionId)
    sessions.value = sessions.value.filter((s) => s.session_id !== sessionId)
    if (currentSessionId.value === sessionId) {
      messages.value = []
      flowNodes.value = []
      if (sessions.value.length > 0) await selectSession(sessions.value[0].session_id)
      else await createSession()
    }
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '删除失败')
  }
}

async function send(): Promise<void> {
  const query = input.value.trim()
  if (!query || streaming.value) return

  input.value = ''
  streaming.value = true
  flowNodes.value = []

  messages.value.push({
    id: `local-user-${Date.now()}`,
    role: 'user',
    content: query,
    citations: [],
    streaming: false,
  })
  // 必须用 reactive：流式回调里会持续改写这个对象，
  // 直接改原始对象不会触发重渲染，回答就不会逐字出现。
  const assistant = reactive<ChatMessage>({
    id: `local-assistant-${Date.now()}`,
    role: 'assistant',
    content: '',
    citations: [],
    streaming: true,
  })
  messages.value.push(assistant)
  scrollToBottom()

  try {
    const response = await chatApi.stream(currentSessionId.value, query)
    for await (const message of readSSE(response)) {
      if (message.event === 'node') {
        upsertNode(parseData<NodeEvent>(message))
      } else if (message.event === 'token') {
        assistant.content += parseData<{ text: string }>(message).text
        scrollToBottom()
      } else if (message.event === 'citation') {
        assistant.citations = parseData<{ citations: Citation[] }>(message).citations
      } else if (message.event === 'error') {
        assistant.content = parseData<{ message: string }>(message).message
      }
    }
  } catch (error) {
    assistant.content = error instanceof ApiError ? error.message : '请求失败'
  } finally {
    assistant.streaming = false
    streaming.value = false
    scrollToBottom()
    await refreshSessions()
  }
}

async function refreshSessions(): Promise<void> {
  try {
    sessions.value = await chatApi.listSessions()
  } catch {
    // 忽略刷新失败，保留本地列表
  }
}

onMounted(async () => {
  try {
    sessions.value = await chatApi.listSessions()
    if (sessions.value.length > 0) {
      // 进入页面自动加载上一次会话；没有则新建
      await selectSession(sessions.value[0].session_id)
    } else {
      await createSession()
    }
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '加载会话列表失败')
  }
})
</script>

<template>
  <div class="chat-page">
    <!-- 会话列表 -->
    <aside class="sessions">
      <div class="sessions-head">
        <span>会话</span>
        <el-button size="small" type="primary" plain :disabled="streaming" @click="createSession">
          新建
        </el-button>
      </div>

      <div class="session-list">
        <div
          v-for="session in sessions"
          :key="session.session_id"
          class="session-item"
          :class="{ active: session.session_id === currentSessionId }"
          @click="selectSession(session.session_id)"
        >
          <span class="session-title">{{ session.title }}</span>
          <el-button
            link
            type="danger"
            size="small"
            :disabled="streaming"
            @click.stop="removeSession(session.session_id)"
          >
            删除
          </el-button>
        </div>

        <div v-if="sessions.length === 0" class="session-empty">暂无会话</div>
      </div>
    </aside>

    <!-- 聊天区 -->
    <section class="panel">
      <div ref="scroller" class="messages">
        <el-empty v-if="messages.length === 0" description="问点什么吧" :image-size="72" />

        <div
          v-for="message in messages"
          :key="message.id"
          class="message"
          :class="message.role"
        >
          <div class="bubble">
            {{ message.content || (message.streaming ? '思考中…' : '') }}
            <span v-if="message.streaming" class="cursor">▍</span>
          </div>

          <div v-if="message.citations.length" class="citations">
            <div class="citations-title">参考来源</div>
            <div v-for="(cite, index) in message.citations" :key="index" class="citation">
              <span class="cite-index">[{{ index + 1 }}]</span>
              <a v-if="cite.url" :href="cite.url" target="_blank" rel="noreferrer">
                {{ cite.title }}
              </a>
              <span v-else>{{ cite.title }}</span>
              <el-tag size="small" :type="cite.source === 'web' ? 'warning' : 'info'">
                {{ cite.source === 'web' ? '网络' : '知识库' }}
              </el-tag>
              <span class="cite-score">{{ cite.score.toFixed(3) }}</span>
            </div>
          </div>
        </div>
      </div>

      <div v-if="flowNodes.length" class="flow-bar">
        <NodeFlow :nodes="flowNodes" />
      </div>

      <div class="composer">
        <el-input
          v-model="input"
          type="textarea"
          :rows="3"
          resize="none"
          placeholder="输入问题，按 Enter 发送，Shift + Enter 换行"
          :disabled="streaming"
          @keydown.enter.exact.prevent="send"
        />
        <el-button type="primary" :loading="streaming" :disabled="!input.trim()" @click="send">
          发送
        </el-button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.chat-page {
  display: flex;
  height: 100%;
  min-height: 0;
}

.sessions {
  width: 240px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: #fff;
  border-right: 1px solid #e4e7ed;
}

.sessions-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px;
  border-bottom: 1px solid #f0f2f5;
  font-weight: 500;
}

.session-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

.session-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  font-size: 14px;
  color: #606266;
}

.session-item:hover {
  background: #f5f7fa;
}

.session-item.active {
  background: #ecf5ff;
  color: #409eff;
}

.session-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-empty {
  padding: 24px 0;
  text-align: center;
  font-size: 13px;
  color: #c0c4cc;
}

.panel {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 24px 32px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.message {
  display: flex;
  flex-direction: column;
  max-width: 72%;
}

.message.user {
  align-self: flex-end;
  align-items: flex-end;
}

.message.assistant {
  align-self: flex-start;
}

.bubble {
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 14px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

.message.user .bubble {
  background: #409eff;
  color: #fff;
}

.message.assistant .bubble {
  background: #fff;
  border: 1px solid #e4e7ed;
  color: #303133;
}

.cursor {
  animation: blink 1s steps(2) infinite;
}

.citations {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  background: #fafafa;
  border: 1px solid #f0f2f5;
  font-size: 12px;
}

.citations-title {
  color: #909399;
  margin-bottom: 4px;
}

.citation {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 2px 0;
  color: #606266;
}

.cite-index {
  color: #909399;
}

.cite-score {
  margin-left: auto;
  color: #c0c4cc;
}

.flow-bar {
  padding: 10px 32px;
  background: #fff;
  border-top: 1px solid #f0f2f5;
}

.composer {
  display: flex;
  gap: 12px;
  align-items: flex-end;
  padding: 16px 32px;
  background: #fff;
  border-top: 1px solid #e4e7ed;
}

@keyframes blink {
  50% {
    opacity: 0;
  }
}
</style>
