<script lang="ts">
import MarkdownIt from 'markdown-it'

// 只允许解析器生成标签。外部图片仅展示替代文字，避免阅读回答时自动发起请求。
const md = new MarkdownIt({ html: false, breaks: true })
md.validateLink = (url) => /^https?:\/\//i.test(url)
md.renderer.rules.image = (tokens, index) => md.utils.escapeHtml(tokens[index].content)
md.renderer.rules.link_open = (tokens, index, options, _env, renderer) => {
  tokens[index].attrSet('target', '_blank')
  tokens[index].attrSet('rel', 'noopener noreferrer')
  return renderer.renderToken(tokens, index, options)
}
md.renderer.rules.table_open = () => '<div class="table-wrap"><table>'
md.renderer.rules.table_close = () => '</table></div>'
</script>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ content: string; streaming: boolean }>()
const html = computed(() => md.render(props.content))
</script>

<template>
  <div class="answer" :class="{ streaming }" v-html="html"></div>
</template>

<style scoped>
.answer {
  line-height: 1.85;
  white-space: normal;
  overflow-wrap: anywhere;
}
.answer :deep(:is(p, ul, ol, blockquote, pre, .table-wrap)) {
  margin: 0.75em 0;
}
.answer :deep(:is(h1, h2, h3, h4, h5, h6)) {
  margin: 1.25em 0 0.45em;
  font-size: 1.05em;
  line-height: 1.5;
  color: var(--navy);
}
.answer :deep(h1) {
  font-size: 1.35em;
}
.answer :deep(h2) {
  font-size: 1.18em;
}
.answer :deep(strong) {
  color: var(--navy);
  font-weight: 650;
}
.answer :deep(:is(ul, ol)) {
  padding-left: 1.65em;
}
.answer :deep(li + li) {
  margin-top: 0.28em;
}
.answer :deep(li::marker) {
  color: var(--teal);
  font-weight: 600;
}
.answer :deep(blockquote) {
  padding: 10px 16px;
  color: #405866;
  background: #f5f8f8;
  border-left: 3px solid #8bb9b4;
}
.answer :deep(hr) {
  margin: 20px 0;
  border: none;
  border-top: 1px solid var(--line);
}
.answer :deep(code) {
  font:
    0.92em/1.65 Consolas,
    monospace;
  background: #eef3f6;
  padding: 2px 5px;
  border-radius: 4px;
}
.answer :deep(pre) {
  overflow-x: auto;
  padding: 14px 18px;
  border-radius: 9px;
  color: #eff8fa;
  background: var(--navy);
}
.answer :deep(pre code) {
  background: none;
  padding: 0;
}
.answer :deep(.table-wrap) {
  overflow-x: auto;
  border-radius: 9px;
  border: 1px solid var(--line);
}
.answer :deep(table) {
  width: 100%;
  border-spacing: 0;
  font-size: 14px;
  text-align: left;
}
.answer :deep(:is(th, td)) {
  min-width: 7em;
  padding: 9px 14px;
  vertical-align: top;
}
.answer :deep(th) {
  color: var(--ocean);
  background: #edf4f4;
  font-weight: 600;
}
.answer :deep(td) {
  border-top: 1px solid var(--line);
}
.answer :deep(tr:nth-child(even)) {
  background: #f9fbfc;
}
.answer > :deep(:first-child),
.answer :deep(blockquote > :first-child) {
  margin-top: 0;
}
.answer > :deep(:last-child),
.answer :deep(blockquote > :last-child) {
  margin-bottom: 0;
}
.streaming > :deep(:last-child::after) {
  content: '▍';
  color: var(--teal);
}
</style>
