<script setup lang="ts">
import { nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import {
  ArrowUp,
  ChatLineRound,
  Delete,
  Expand,
  Plus,
  Search,
  Close,
} from '@element-plus/icons-vue'
import SkylineArt from '@/components/SkylineArt.vue'
import AnswerMarkdown from '@/components/AnswerMarkdown.vue'
import NodeFlow from '@/components/NodeFlow.vue'
import type { FlowNode } from '@/types/flow'
import {
  chatApi,
  type Citation,
  type NodeEvent,
  type RetrievalTrace,
  type SessionInfo,
} from '@/api/chat'
import { ApiError } from '@/api/client'
import { parseData, readSSE } from '@/api/sse'

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations: Citation[]
  trace?: RetrievalTrace | null
  streaming: boolean
  error?: boolean
}

const historyOpen = ref(false)
const composer = ref<HTMLTextAreaElement | null>(null)
const suggestions = [
  '银行办理提前支取需要哪些材料？',
  '证券发行的信息披露有哪些要求？',
  '保险合同的免责条款有哪些？',
]
function prepare(question: string) {
  input.value = question
  composer.value?.focus()
}
function onKeydown(event: KeyboardEvent) {
  if (event.isComposing || event.shiftKey) return
  event.preventDefault()
  void send()
}
const sessions = ref<SessionInfo[]>([])
const currentSessionId = ref<string | null>(null)
const messages = ref<ChatMessage[]>([])
const flowNodes = ref<FlowNode[]>([])
const input = ref('')
const streaming = ref(false)
const scroller = ref<HTMLDivElement | null>(null)
const domainNames: Record<string, string> = {
  banking: '银行',
  insurance: '保险',
  securities: '证券',
}
const channelNames: Record<string, string> = {
  hybrid: '混合检索',
  hyde: 'HyDE',
  web: '网络检索',
  graph: '图谱扩展',
}
const graphRelations = {
  NEXT: '相邻',
  SAME_ARTICLE: '同条续文',
  REFERENCES: '引用',
  REFERENCED_BY: '被引用',
}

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
  if (currentSessionId.value !== sessionId) return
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
  historyOpen.value = false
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

  // 同一帧内收到的多个 token 只解析一次 Markdown。
  let pending = ''
  let frame: number | undefined
  function flush() {
    frame = undefined
    if (!pending || assistant.error) return
    assistant.content += pending
    pending = ''
    scrollToBottom()
  }

  try {
    const response = await chatApi.stream(currentSessionId.value, query)
    let finished = false
    for await (const message of readSSE(response)) {
      if (message.event === 'node') {
        upsertNode(parseData<NodeEvent>(message))
      } else if (message.event === 'token') {
        pending += parseData<{ text: string }>(message).text
        frame ??= requestAnimationFrame(flush)
      } else if (message.event === 'citation') {
        assistant.citations = parseData<{ citations: Citation[] }>(message).citations
      } else if (message.event === 'error') {
        finished = true
        assistant.error = true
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
    assistant.error = true
    assistant.citations = []
    assistant.content = error instanceof Error ? error.message : '请求失败'
  } finally {
    if (frame !== undefined) cancelAnimationFrame(frame)
    flush()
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
  <div class="chat-page" @keydown.esc="historyOpen = false">
    <button
      v-if="historyOpen"
      aria-label="关闭会话列表"
      class="scrim"
      @click="historyOpen = false"
    />
    <aside class="sessions" :class="{ open: historyOpen }">
      <button class="new" :disabled="streaming" @click="createSession">
        <el-icon :size="18"><Plus /></el-icon>新建会话
      </button>
      <h2>
        历史会话
        <button class="mobile" aria-label="关闭" @click="historyOpen = false">
          <el-icon><Close /></el-icon>
        </button>
      </h2>
      <div class="session-list">
        <div
          v-for="session in sessions"
          :key="session.session_id"
          class="session"
          :class="{ active: session.session_id === currentSessionId }"
        >
          <button
            :disabled="streaming"
            class="session-name"
            :title="session.title"
            @click="selectSession(session.session_id)"
          >
            <el-icon :size="17"><ChatLineRound /></el-icon>
            <span>{{ session.title }}</span>
          </button>
          <button
            class="remove"
            aria-label="删除会话"
            :disabled="streaming"
            @click="removeSession(session.session_id)"
          >
            <el-icon :size="15"><Delete /></el-icon>
          </button>
        </div>
        <p v-if="!sessions.length" class="session-empty">暂无会话</p>
      </div>
    </aside>
    <section class="panel" :class="{ intro: !messages.length }">
      <div class="mobile toolbar">
        <button @click="historyOpen = true">
          <el-icon><Expand /></el-icon> 历史会话
        </button>
        <button :disabled="streaming" @click="createSession">
          <el-icon><Plus /></el-icon> 新建
        </button>
      </div>
      <div v-if="!messages.length" class="welcome">
        <SkylineArt class="city" />
        <h1>今天想查找什么？</h1>
        <p>检索金融文档，查阅回答依据</p>
      </div>
      <div v-else ref="scroller" class="messages">
        <div v-for="message in messages" :key="message.id" class="message" :class="message.role">
          <div class="bubble">
            <AnswerMarkdown
              v-if="message.role === 'assistant' && message.content && !message.error"
              :content="message.content"
              :streaming="message.streaming"
            />
            <template v-else>{{
              message.content || (message.streaming ? '思考中…' : '')
            }}</template>
          </div>

          <div v-if="message.citations.length" class="citations">
            <div class="citations-title">参考来源</div>
            <div v-for="(cite, index) in message.citations" :key="index" class="citation">
              <span class="cite-index">[{{ index + 1 }}]</span>
              <a
                v-if="cite.url && /^https?:\/\//i.test(cite.url)"
                :href="cite.url"
                target="_blank"
                rel="noreferrer"
              >
                {{ cite.title }}
              </a>
              <span v-else>{{ cite.title }}</span>
              <span v-if="cite.graph_path"
                >图谱 · {{ cite.graph_path.from_title }}
                {{ graphRelations[cite.graph_path.relation] }} {{ cite.graph_path.to_title }}</span
              >
              <span v-if="cite.chunk_index != null">块 {{ cite.chunk_index + 1 }}</span>
              <el-tag
                size="small"
                :type="cite.primary ? 'success' : cite.source === 'web' ? 'warning' : 'info'"
              >
                {{ cite.primary ? '知识库 · 主要依据' : cite.source === 'web' ? '网络' : '知识库' }}
              </el-tag>
              <span class="cite-score" title="模型重排原始分">{{ cite.score.toFixed(3) }}</span>
            </div>
          </div>

          <details v-if="message.trace?.recall" class="trace">
            <summary>
              检索详情　保留 {{ message.trace.kept }} / {{ message.trace.reranked?.length }} 条
              <span v-if="Object.keys(message.trace.errors ?? {}).length" class="warning">
                部分检索失败
              </span>
            </summary>
            <p>领域　{{ message.trace.domains?.map((d) => domainNames[d] ?? d).join('、') }}</p>
            <p>改写　{{ message.trace.rewritten_query }}</p>
            <p>
              混合检索 {{ message.trace.recall.hybrid }} 条　HyDE {{ message.trace.recall.hyde }} 条
              　融合 {{ message.trace.fused?.length }} 条 · 网络
              {{ message.trace.web_enabled ? message.trace.recall.web + ' 条' : '未启用' }}
              <template v-if="message.trace.recall.graph != null">
                · 图谱扩展 {{ message.trace.recall.graph }} 条</template
              >
            </p>
            <p v-for="(reason, key) in message.trace.errors" :key="key" class="warning">
              {{ channelNames[key] ?? key }}失败，已跳过（{{ reason }}）
            </p>
            <ol v-if="message.trace.reranked?.length">
              <li v-for="(doc, i) in message.trace.reranked" :key="i">
                <span v-if="doc.source"
                  >{{ doc.graph_path ? '图谱扩展' : doc.source === 'local' ? '知识库' : '网络' }} ·
                </span>
                原分 {{ doc.score.toFixed(4) }}
                <span
                  v-if="doc.ranking_score != null && doc.ranking_score !== doc.score"
                  class="boost"
                >
                  → 加权 {{ doc.ranking_score.toFixed(4) }}
                </span>
                　{{ doc.title }}
                <span v-if="i >= (message.trace.kept ?? 0)">（已过滤）</span>
              </li>
            </ol>
          </details>
        </div>
      </div>

      <div class="dock">
        <details v-if="flowNodes.length" class="progress" :open="streaming">
          <summary>{{ streaming ? '正在处理问题' : '检索流程' }}</summary>
          <NodeFlow :nodes="flowNodes" />
        </details>
        <div class="composer">
          <textarea
            ref="composer"
            v-model="input"
            rows="2"
            aria-label="输入问题"
            placeholder="输入问题，查询银行、证券或保险资料…"
            :disabled="streaming"
            @keydown.enter="onKeydown"
          />
          <div class="tools">
            <span
              ><el-icon :size="16"><Search /></el-icon> 知识库检索</span
            >
            <small>Shift + Enter 换行</small>
            <button :disabled="streaming || !input.trim()" aria-label="发送" @click="send">
              <el-icon :size="21"><ArrowUp /></el-icon>
            </button>
          </div>
        </div>
        <div v-if="!messages.length" class="examples">
          <button v-for="q in suggestions" :key="q" @click="prepare(q)">{{ q }}</button>
        </div>
        <p v-else class="notice">请核对引用原文，回答仅供参考。</p>
      </div>
    </section>
  </div>
</template>
<style scoped>
.chat-page {
  display: flex;
  height: 100%;
  position: relative;
}
.sessions {
  width: clamp(230px, 20vw, 300px);
  padding: 26px 18px;
  border-right: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  background: var(--paper);
}
.new {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 9px;
  color: white;
  background: var(--ocean);
  padding: 11px;
  border-radius: 9px;
}
.new:hover {
  background: var(--navy);
}
.sessions h2 {
  font-size: 13px;
  font-weight: 500;
  color: var(--muted);
  margin: 30px 10px 12px;
  display: flex;
  justify-content: space-between;
}
.session-list {
  overflow: auto;
}
.session {
  display: flex;
  align-items: center;
  color: #405866;
  margin-bottom: 5px;
  border-radius: 8px;
}
.session:hover {
  background: #e9eef2;
}
.session.active {
  background: #deedeb;
  color: #085a56;
  font-weight: 500;
}
.session-name {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 10px;
  text-align: left;
  padding: 11px 0 11px 11px;
  min-width: 0;
}
.session-name span {
  text-overflow: ellipsis;
  overflow: hidden;
  white-space: nowrap;
}
.remove {
  padding: 8px;
  margin-right: 3px;
  color: var(--muted);
  opacity: 0;
}
.session:hover .remove,
.remove:focus-visible {
  opacity: 1;
}
.remove:hover {
  color: var(--red);
}
.session-empty {
  color: var(--muted);
  padding: 8px;
}
.mobile,
.scrim {
  display: none;
}
.panel {
  flex: 1;
  min-width: 0;
  background: white;
  display: flex;
  flex-direction: column;
}
.intro {
  overflow: auto;
}
.welcome {
  text-align: center;
  margin: auto 0 26px;
  padding-top: 24px;
}
.city {
  width: min(440px, 65%);
  color: #52847f;
  --sky-bg: white;
  display: block;
  margin: 0 auto 15px;
}
.welcome h1 {
  font-size: clamp(26px, 2.4vw, 36px);
  letter-spacing: 0.03em;
}
.welcome p {
  margin-top: 10px;
  color: var(--muted);
}
.messages {
  flex: 1;
  padding: 34px 32px 16px;
  overflow-y: auto;
}
.message {
  margin: 0 auto 28px;
  max-width: 790px;
  overflow-wrap: anywhere;
}
.bubble {
  white-space: pre-wrap;
  font-size: 15px;
  line-height: 1.95;
}
.user .bubble {
  margin-left: auto;
  width: fit-content;
  max-width: 86%;
  background: #edf3f6;
  padding: 11px 20px;
  border-radius: 16px 16px 3px 16px;
}
.assistant .bubble::before {
  content: 'Fina';
  display: block;
  font: 600 19px/1.5 var(--serif);
  color: var(--teal);
  margin-bottom: 7px;
}
.boost {
  color: var(--teal);
}
.citations {
  margin: 20px 0 10px;
  padding-left: 16px;
  border-left: 2px solid #d5b278;
  font-size: 13px;
}
.citations-title {
  font-weight: 600;
  margin-bottom: 7px;
}
.citation {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 4px;
}
.cite-index,
.cite-score,
.trace,
.progress {
  color: var(--muted);
  font-size: 13px;
}
.trace {
  margin-top: 15px;
}
summary {
  cursor: pointer;
  width: fit-content;
}
.trace p,
.trace ol {
  margin: 6px 0 0;
}
.trace ol {
  padding-left: 20px;
}
.warning {
  color: var(--red);
}
.dock {
  width: min(790px, 100% - 64px);
  margin: 0 auto;
  padding-bottom: 18px;
}
.intro .dock {
  margin-bottom: auto;
  padding-bottom: 8vh;
}
.progress {
  max-height: 22vh;
  overflow: auto;
  padding: 8px 0;
}
.progress[open] summary {
  margin-bottom: 12px;
}
.composer {
  border: 1px solid #cad8de;
  border-radius: 18px;
  padding: 18px 20px 14px;
  box-shadow: 0 6px 28px #0e35440c;
}
.composer:focus-within {
  border-color: #4c9489;
  box-shadow: 0 6px 32px #22594d16;
}
textarea {
  width: 100%;
  resize: none;
  display: block;
  border: 0;
  padding: 0;
  font-size: 16px;
  outline: none;
  background: transparent;
}
textarea::placeholder {
  color: #7a8a95;
}
.tools,
.tools span,
.tools button {
  display: flex;
  align-items: center;
}
.tools {
  margin-top: 8px;
  gap: 15px;
}
.tools span {
  margin-right: auto;
  font-size: 13px;
  color: var(--teal);
  gap: 6px;
}
.tools small,
.notice {
  color: var(--muted);
  font-size: 12px;
}
.tools button {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  justify-content: center;
  color: white;
  background: var(--teal);
}
.tools button:hover:not(:disabled) {
  background: var(--navy);
}
.examples {
  display: flex;
  gap: 10px;
  justify-content: center;
  flex-wrap: wrap;
  margin-top: 22px;
}
.examples button {
  font-size: 13px;
  color: #50636e;
  padding: 7px 12px;
  border-radius: 7px;
  background: var(--paper);
}
.examples button:hover {
  color: var(--teal);
  background: #e6f1ef;
}
.notice {
  text-align: center;
  margin-top: 12px;
}
@media (hover: none) {
  .remove {
    opacity: 1;
  }
}
@media (max-width: 800px) {
  .sessions {
    position: absolute;
    inset: 0 auto 0 0;
    z-index: 2;
    width: min(85%, 310px);
  }
  .sessions:not(.open) {
    display: none;
  }
  .mobile,
  .scrim {
    display: block;
  }
  .scrim {
    position: absolute;
    inset: 0;
    background: #0c2b3b66;
    z-index: 1;
  }
  .toolbar {
    padding: 12px 18px;
    display: flex;
    justify-content: space-between;
    color: var(--muted);
  }
  .welcome {
    margin-bottom: 20px;
  }
  .messages {
    padding: 14px 18px;
  }
  .dock {
    width: calc(100% - 32px);
    padding-bottom: 14px;
  }
  .intro .dock {
    padding-bottom: 24px;
  }
  .composer {
    padding: 14px;
  }
  .tools small {
    display: none;
  }
  .examples {
    flex-direction: column;
    align-items: center;
    gap: 6px;
    margin-top: 14px;
  }
}
</style>
