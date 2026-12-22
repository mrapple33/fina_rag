<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ArrowLeft, ArrowRight, Back, Search, Share, Refresh } from '@element-plus/icons-vue'
import GraphCanvas from '@/components/GraphCanvas.vue'
import { graphApi, type GraphNode, type Neighborhood, type Neighbor } from '@/api/graph'

const domains: Record<string, string> = {
  '': '全部',
  banking: '银行',
  securities: '证券',
  insurance: '保险',
}
const kinds = {
  Domain: '领域',
  Document: '文档',
  Chapter: '章节',
  Article: '条款',
  Chunk: '文本块',
}
const relations = {
  CONTAINS: ['包含', '所属'],
  NEXT: ['下一条', '上一条'],
  REFERENCES: ['引用', '被引用'],
  HAS_CHUNK: ['对应原文', '来源'],
}
function relation(edge: Neighbor) {
  return relations[edge.rel][edge.outgoing ? 0 : 1]
}
const domain = ref(''),
  query = ref(''),
  keyword = ref('')
const items = ref<GraphNode[]>([]),
  data = ref<Neighborhood>()
const more = ref(false),
  offset = ref(0),
  busy = ref(false),
  error = ref('')
const history = ref<{ key: string; offset: number }[]>([])
let requestId = 0
async function run(load: (id: number) => Promise<void>) {
  const id = ++requestId
  busy.value = true
  error.value = ''
  try {
    await load(id)
  } catch (e) {
    if (id === requestId) error.value = e instanceof Error ? e.message : '加载失败，请重试。'
  } finally {
    if (id === requestId) busy.value = false
  }
}
async function search(append = false) {
  if (!append) {
    items.value = []
    data.value = undefined
    history.value = []
    more.value = false
    keyword.value = query.value.trim()
  }
  await run(async (id) => {
    const result = await graphApi.search(domain.value, keyword.value, items.value.length)
    if (id !== requestId) return
    items.value.push(...result.items)
    more.value = result.more
    if (!append && result.items[0]) await openNode(result.items[0].key, 0, 'root')
  })
}
async function openNode(key: string, skip = 0, mode: 'next' | 'page' | 'root' | 'back' = 'next') {
  await run(async (id) => {
    const result = await graphApi.neighbors(key, skip)
    if (id !== requestId) return
    if (mode === 'root') history.value = []
    if (mode === 'back') history.value.pop()
    if (mode === 'next' && data.value)
      history.value.push({ key: data.value.center.key, offset: offset.value })
    data.value = result
    offset.value = skip
  })
}
function filterBy(code: string) {
  domain.value = code
  void search()
}
function reload() {
  query.value = ''
  void search()
}
function back() {
  const prev = history.value.at(-1)
  if (prev) void openNode(prev.key, prev.offset, 'back')
}
onMounted(() => search())
</script>

<template>
  <div class="page">
    <div class="heading">
      <h1>知识图谱</h1>
      <div class="domains" aria-label="领域筛选">
        <button
          v-for="(label, code) in domains"
          :key="code"
          :aria-pressed="domain === code"
          @click="filterBy(String(code))"
        >
          {{ label }}
        </button>
      </div>
    </div>
    <div class="workspace" :aria-busy="busy">
      <aside class="catalog">
        <form @submit.prevent="search()">
          <input
            v-model="query"
            type="search"
            aria-label="搜索图谱"
            maxlength="100"
            placeholder="文档名、章节或条号"
          />
          <button aria-label="搜索">
            <el-icon><Search /></el-icon>
          </button>
        </form>
        <div class="caption">
          {{ keyword ? '搜索结果' : '文档目录'
          }}<button class="text-button" aria-label="刷新目录" @click="search()">
            <el-icon><Refresh /></el-icon>
          </button>
        </div>
        <div class="entries">
          <button
            v-for="n in items"
            :key="n.key"
            :class="{
              active:
                n.key === data?.center.key ||
                (n.kind === 'Document' && data?.center.doc_id === n.doc_id),
            }"
            @click="openNode(n.key, 0, 'root')"
          >
            <small>{{ domains[n.domain] }}　{{ kinds[n.kind] }}</small>
            <strong>{{ n.title }}</strong>
            <small v-if="n.file_name && n.kind !== 'Document'">{{ n.file_name }}</small>
          </button>
          <button class="text-button" v-if="more" @click="search(true)" :disabled="busy">
            加载更多
          </button>
        </div>
      </aside>

      <template v-if="data && !error">
        <section class="view">
          <div class="toolbar">
            <button class="text-button" @click="back" :disabled="!history.length">
              <el-icon><Back /></el-icon>返回
            </button>
            <span :title="data.center.file_name">{{
              data.center.file_name || domains[data.center.domain]
            }}</span>
          </div>
          <GraphCanvas :data="data" :labels="kinds" @select="openNode" />
          <div class="footer">
            <span>{{ busy ? '加载中…' : '选择节点查看关联' }}</span>
            <div class="pager" v-if="offset || data.more">
              <button
                :disabled="!offset || busy"
                aria-label="上一组"
                @click="openNode(data.center.key, offset - 8, 'page')"
              >
                <el-icon><ArrowLeft /></el-icon>
              </button>
              第 {{ offset / 8 + 1 }} 组
              <button
                :disabled="!data.more || busy"
                aria-label="下一组"
                @click="openNode(data.center.key, offset + 8, 'page')"
              >
                <el-icon><ArrowRight /></el-icon>
              </button>
            </div>
          </div>
        </section>

        <aside class="detail">
          <div class="info">
            <small>{{ domains[data.center.domain] }}　/　{{ kinds[data.center.kind] }}</small>
            <h2>{{ data.center.title }}</h2>
            <p v-if="data.warning" class="warning">{{ data.warning }}</p>
            <div v-if="data.content" class="content">{{ data.content }}</div>
          </div>
          <div class="caption">关联节点</div>
          <button
            v-for="(edge, i) in data.neighbors"
            :key="i"
            class="edge"
            @click="openNode(edge.node.key)"
          >
            <b>{{ i + 1 }}</b>
            <span
              ><small>{{ relation(edge) }}</small
              >{{ edge.node.title }}</span
            >
            <el-icon><ArrowRight /></el-icon>
          </button>
          <p v-if="!data.neighbors.length">暂无关联节点</p>
        </aside>
      </template>
      <div v-else class="empty" role="status">
        <el-icon :size="40"><Share /></el-icon>
        <h2>
          {{
            error
              ? '无法加载图谱'
              : busy
                ? '正在读取图谱'
                : keyword
                  ? '没有匹配的节点'
                  : '暂无图谱数据'
          }}
        </h2>
        <p v-if="!busy">
          {{
            error ||
            (keyword
              ? '请尝试文档名或完整条号，如“第三十七条”。'
              : '导入文档或回填已有文档后，可在这里查看章节、条款和原文。')
          }}
        </p>
        <button
          v-if="!busy"
          class="text-button"
          @click="reload"
        >
          <el-icon><Refresh /></el-icon>{{ error ? '重新连接' : '刷新目录' }}
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.page {
  width: min(1720px, 94%);
  margin: auto;
  height: 100%;
  min-height: 670px;
  display: flex;
  flex-direction: column;
  padding: 26px 0 32px;
}
.heading,
.caption,
.toolbar,
.footer,
.pager,
.edge,
form,
.domains {
  display: flex;
  align-items: center;
}
.heading,
.caption,
.toolbar,
.footer {
  justify-content: space-between;
}
.heading {
  margin-bottom: 22px;
  gap: 12px;
  flex-wrap: wrap;
}
.domains {
  border: 1px solid #d5dfe5;
  border-radius: 9px;
  padding: 3px;
  background: white;
}
.domains button {
  padding: 5px clamp(10px, 1.8vw, 30px);
  border-radius: 6px;
  color: #516875;
  font-weight: 500;
}
.domains button[aria-pressed='true'] {
  background: var(--navy);
  color: white;
}
.workspace {
  display: grid;
  grid-template-columns: clamp(236px, 21vw, 335px) minmax(0, 1fr) clamp(220px, 19vw, 300px);
  flex: 1;
  min-height: 0;
  grid-template-rows: 100%;
  background: white;
  border: 1px solid #d8e2e7;
  border-radius: 14px;
  overflow: hidden;
  box-shadow: 0 6px 24px #143f5110;
}
.catalog,
.view {
  display: flex;
  min-height: 0;
  flex-direction: column;
}
.catalog {
  border-right: 1px solid var(--line);
  padding: 20px 0 8px;
}
form {
  margin: 0 18px;
  border: 1px solid #cad7dc;
  border-radius: 7px;
  padding-left: 10px;
}
form:focus-within {
  border-color: var(--teal);
}
form input {
  flex: 1;
  min-width: 0;
  outline: none;
  border: none;
  background: none;
  font: inherit;
  font-size: 13px;
}
form button {
  width: 39px;
  height: 39px;
  font-size: 18px;
  color: var(--teal);
}
.caption {
  font-weight: 600;
  padding: 19px 20px 10px;
}
.entries,
.detail {
  overflow: auto;
}
.entries button {
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  text-align: left;
  gap: 3px;
  border-left: 3px solid transparent;
  padding: 13px 18px;
  overflow-wrap: anywhere;
}
.entries strong {
  font-weight: 500;
}
.entries button:hover,
.edge:hover {
  background: #f4f8fa;
}
.entries button.active {
  background: #e8f4f2;
  color: #054f49;
  border-color: var(--teal);
}
small,
.footer,
.toolbar {
  font-size: 12px;
  color: #556e7a;
}
.active small,
.info small {
  color: var(--teal);
}
.toolbar,
.footer {
  height: 52px;
  padding: 0 18px;
  gap: 12px;
  flex: none;
}
.toolbar {
  border-bottom: 1px solid var(--line);
  justify-content: flex-start;
}
.toolbar button {
  flex: none;
}
.toolbar span {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
}
.footer {
  border-top: 1px solid var(--line);
}
.pager {
  gap: 10px;
}
.pager button {
  width: 28px;
  height: 28px;
  border: 1px solid var(--line);
  border-radius: 5px;
}
.detail {
  border-left: 1px solid var(--line);
  overflow-wrap: anywhere;
}
.info {
  padding: 24px 20px;
  border-bottom: 1px solid var(--line);
}
h2 {
  font-size: 19px;
  margin-top: 8px;
}
.content {
  font: 16px/1.95 var(--serif);
  white-space: pre-wrap;
  margin-top: 16px;
}
.warning {
  color: var(--red);
  margin-top: 12px;
}
.edge {
  width: 100%;
  gap: 12px;
  padding: 11px 20px;
  text-align: left;
}
.edge span {
  flex: 1;
}
.edge small {
  display: block;
}
.edge b {
  display: grid;
  place-items: center;
  min-width: 23px;
  height: 23px;
  background: #edf3f5;
  border-radius: 50%;
  font: 600 12px Georgia;
  color: var(--ocean);
}
.edge .el-icon {
  color: var(--muted);
}
.empty {
  grid-column: 2/-1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 30px;
  gap: 12px;
  color: var(--muted);
}
.empty h2 {
  color: var(--ink);
}
.empty > .el-icon {
  color: var(--teal);
}
@media (max-width: 1020px) {
  .page {
    height: auto;
  }
  .workspace {
    grid-template-columns: 235px minmax(0, 1fr);
    grid-template-rows: 570px auto;
  }
  .detail {
    grid-column: 1/-1;
    border-left: 0;
    border-top: 1px solid var(--line);
  }
  .edge {
    width: 50%;
    display: inline-flex;
  }
}
@media (max-width: 750px) {
  .page {
    width: 94%;
    padding-top: 16px;
    min-height: 0;
  }
  .heading {
    margin-bottom: 14px;
  }
  .domains button {
    padding: 4px 8px;
    font-size: 13px;
  }
  .workspace {
    display: flex;
    flex-direction: column;
  }
  .catalog {
    border-right: 0;
    border-bottom: 1px solid var(--line);
    padding: 12px 0;
  }
  .catalog .caption {
    display: none;
  }
  .entries {
    display: flex;
    margin-top: 8px;
  }
  .entries:empty {
    display: none;
  }
  .entries button {
    flex: 0 0 204px;
    padding: 6px 12px;
    font-size: 12px;
  }
  .entries strong,
  .entries small {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 100%;
  }
  .view {
    min-height: 430px;
  }
  .toolbar,
  .footer {
    height: 44px;
    padding: 0 12px;
  }
  .empty {
    min-height: 330px;
  }
  .edge {
    width: 100%;
  }
}
</style>
