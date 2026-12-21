<script setup lang="ts">
import { nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import NodeFlow from '@/components/NodeFlow.vue'
import type { FlowNode } from '@/types/flow'
import { chatApi, type Citation, type NodeEvent, type RetrievalTrace, type SessionInfo } from '@/api/chat'
import { ApiError } from '@/api/client'
import { parseData, readSSE } from '@/api/sse'

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations: Citation[]
  trace?: RetrievalTrace | null
  streaming: boolean
}

const sessions = ref<SessionInfo[]>([])
const currentSessionId = ref<string | null>(null)
const messages = ref<ChatMessage[]>([])
const flowNodes = ref<FlowNode[]>([])
const input = ref('')
const streaming = ref(false)
const scroller = ref<HTMLDivElement | null>(null)
const domainNames: Record<string, string> = { banking: '银行', insurance: '保险', securities: '证券' }
const channelNames: Record<string, string> = { hybrid: '混合检索', hyde: 'HyDE', web: '网络检索' }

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
    trace: m.trace,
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
    let finished = false
    for await (const message of readSSE(response)) {
      if (message.event === 'node') {
        upsertNode(parseData<NodeEvent>(message))
      } else if (message.event === 'token') {
        assistant.content += parseData<{ text: string }>(message).text
        scrollToBottom()
      } else if (message.event === 'citation') {
        assistant.citations = parseData<{ citations: Citation[] }>(message).citations
      } else if (message.event === 'error') {
        finished = true
        assistant.citations = []
        assistant.content = parseData<{ message: string }>(message).message
      } else if (message.event === 'done') {
        const data = parseData<{ session_id: string; trace?: RetrievalTrace }>(message)
        currentSessionId.value = data.session_id
        assistant.trace = data.trace
        finished = true
      }
    }
    if (!finished) throw new Error('响应中断，请刷新会话确认结果')
  } catch (error) {
    assistant.citations = []
    assistant.content = error instanceof Error ? error.message : '请求失败'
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
              <span v-if="cite.chunk_index != null">块 {{ cite.chunk_index + 1 }}</span>
              <el-tag size="small" :type="cite.source === 'web' ? 'warning' : 'info'">
                {{ cite.source === 'web' ? '网络' : '知识库' }}
              </el-tag>
              <span class="cite-score">{{ cite.score.toFixed(3) }}</span>
            </div>
          </div>

          <details v-if="message.trace?.recall" class="trace">
            <summary>
              检索详情 · 保留 {{ message.trace.kept }} / {{ message.trace.reranked?.length }} 条
              <span v-if="Object.keys(message.trace.errors ?? {}).length" class="warning">
                部分检索失败
              </span>
            </summary>
            <p>领域　{{ message.trace.domains?.map(d => domainNames[d] ?? d).join('、') }}</p>
            <p>改写　{{ message.trace.rewritten_query }}</p>
            <p>
              混合检索 {{ message.trace.recall.hybrid }} 条 · HyDE {{ message.trace.recall.hyde }} 条
              · 融合 {{ message.trace.fused?.length }} 条 ·
              网络 {{ message.trace.web_enabled ? message.trace.recall.web + ' 条' : '未启用' }}
            </p>
            <p v-for="(reason, key) in message.trace.errors" :key="key" class="warning">
              {{ channelNames[key] ?? key }}失败，已跳过（{{ reason }}）
            </p>
            <ol v-if="message.trace.reranked?.length">
              <li v-for="(doc, i) in message.trace.reranked" :key="i">
                {{ doc.score.toFixed(4) }} · {{ doc.title }}
                <span v-if="i >= (message.trace.kept ?? 0)">（已过滤）</span>
              </li>
            </ol>
          </details>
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

/* ---------------------------------------------------------------- 会话栏 */
.sessions {
  width: 248px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: var(--sheet);
  border-right: 1px solid var(--rule);
}

.sessions-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px;
  border-bottom: 1px solid var(--rule-soft);
  font-size: var(--t-sm);
  font-weight: 600;
  color: var(--ink);
}

.sessions-head :deep(.el-button) {
  height: 26px;
  padding: 0 10px;
  font-size: var(--t-xs);
}

.session-list {
  flex: 1;
  overflow-y: auto;
  padding: 6px 0;
}

.session-item {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 16px;
  font-size: var(--t-sm);
  color: var(--ink-2);
  cursor: pointer;
  transition:
    background 0.15s,
    color 0.15s;
}

.session-item:hover {
  background: var(--paper);
  color: var(--ink);
}

/* 当前会话用左侧色条标记，不做整块填充 */
.session-item.active {
  background: var(--pine-wash);
  color: var(--pine);
  font-weight: 600;
}

.session-item.active::before {
  content: '';
  position: absolute;
  inset: 0 auto 0 0;
  width: 2px;
  background: var(--pine);
}

.session-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-item :deep(.el-button) {
  opacity: 0;
  font-size: var(--t-xs);
  color: var(--ink-3);
  transition: opacity 0.15s;
}

.session-item:hover :deep(.el-button),
.session-item.active :deep(.el-button) {
  opacity: 1;
}

.session-item :deep(.el-button:hover) {
  color: var(--brick);
}

.session-empty {
  padding: 28px 0;
  text-align: center;
  font-size: var(--t-xs);
  color: var(--ink-3);
}

/* ---------------------------------------------------------------- 聊天区 */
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
  padding: 28px 40px;
  display: flex;
  flex-direction: column;
  gap: 22px;
}

/* 答案栏宽控制在 80 字符以内 */
.message {
  display: flex;
  flex-direction: column;
  max-width: 42rem;
}

/* Element Plus 默认的空状态插画与这套克制的风格冲突，隐掉只留文字 */
.messages :deep(.el-empty__image) {
  display: none;
}

.messages :deep(.el-empty) {
  padding: 48px 0;
}

.message.user {
  align-self: flex-end;
  align-items: flex-end;
  max-width: 30rem;
}

.message.assistant {
  align-self: flex-start;
}

.bubble {
  padding: 14px 18px;
  font-size: var(--t-base);
  line-height: 1.8;
  white-space: pre-wrap;
  word-break: break-word;
}

/* 提问：松绿实底 */
.message.user .bubble {
  padding: 9px 14px;
  border-radius: 2px;
  background: var(--pine);
  color: #fff;
}

/* 回答：像一段引文——白底、发丝线、左侧一道松绿竖线 */
.message.assistant .bubble {
  border: 1px solid var(--rule);
  border-left: 2px solid var(--pine);
  border-radius: 2px;
  background: var(--sheet);
  color: var(--ink);
}

.cursor {
  margin-left: 2px;
  color: var(--pine);
  animation: blink 1s steps(2) infinite;
}

/* ---------------------------------------------------------------- 参考来源 */
.trace {
  margin-top: 10px;
  font-size: var(--t-xs);
  color: var(--ink-2);
  line-height: 1.75;
  overflow-wrap: anywhere;
}

.trace summary {
  cursor: pointer;
  color: var(--pine);
}

.trace p, .trace ol {
  margin: 4px 0;
}

.trace .warning {
  color: var(--brick);
}

.citations {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--rule-soft);
  font-size: var(--t-xs);
}

.citations-title {
  margin-bottom: 6px;
  color: var(--ink-3);
}

.citation {
  display: flex;
  flex-wrap: wrap;
  overflow-wrap: anywhere;
  align-items: center;
  gap: 8px;
  padding: 4px 0;
  color: var(--ink-2);
}

.cite-index {
  color: var(--brass);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.citation a {
  color: var(--ink-2);
  text-decoration: none;
  border-bottom: 1px solid var(--rule);
}

.citation a:hover {
  color: var(--pine);
  border-bottom-color: var(--pine);
}

.citation :deep(.el-tag) {
  --el-tag-bg-color: transparent;
  --el-tag-border-color: var(--rule);
  --el-tag-text-color: var(--ink-3);

  height: 18px;
  padding: 0 5px;
  font-size: 11px;
  font-weight: 400;
}

.citation :deep(.el-tag--warning) {
  --el-tag-border-color: #e6dabb;
  --el-tag-text-color: var(--brass);
}

.cite-score {
  margin-left: auto;
  color: var(--ink-3);
  font-variant-numeric: tabular-nums;
}

/* ---------------------------------------------------------------- 底部 */
.flow-bar {
  padding: 12px 40px;
  background: var(--sheet);
  border-top: 1px solid var(--rule-soft);
}

.composer {
  display: flex;
  gap: 12px;
  align-items: flex-end;
  padding: 16px 40px 20px;
  background: var(--sheet);
  border-top: 1px solid var(--rule);
}

.composer :deep(.el-textarea__inner) {
  padding: 10px 12px;
  font-size: var(--t-base);
  line-height: 1.7;
  border-radius: 2px;
}

.composer :deep(.el-button) {
  height: 40px;
  padding: 0 22px;
}

@keyframes blink {
  50% {
    opacity: 0;
  }
}

@media (max-width: 900px) {
  .sessions {
    width: 200px;
  }

  .messages,
  .flow-bar,
  .composer {
    padding-left: 20px;
    padding-right: 20px;
  }
}
</style>
