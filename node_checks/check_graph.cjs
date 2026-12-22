/** 从项目根运行，使用 app/dist 和虚构接口数据。 */
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const path = require('node:path')
const origin = 'http://127.0.0.1:5189'
const doc = {
  key: 'doc',
  title: '人身保险公司保险条款和保险费率管理办法.pdf',
  kind: 'Document',
  domain: 'insurance',
  doc_id: '1',
}
const article = { ...doc, key: 'a', kind: 'Article', title: '第三十七条', file_name: doc.title }
const edge = (key, title, kind, rel, outgoing = true) => ({
  node: { ...article, key, title, kind },
  rel,
  outgoing,
})
const links = [
  edge('b', '第二十一条', 'Article', 'REFERENCES'),
  edge('c', '第三十六条', 'Article', 'NEXT', false),
  edge('d', '第三十八条', 'Article', 'NEXT'),
  edge('e', '文本块 23', 'Chunk', 'HAS_CHUNK'),
  edge('f', '第五章 监督管理', 'Chapter', 'CONTAINS', false),
]
const chapters = Array.from({ length: 8 }, (_, i) =>
  edge(
    'h' + i,
    '第' +
      '一二三四五六七八'[i] +
      '章 ' +
      ['总则', '基本要求', '审批与备案', '使用管理', '监督管理', '法律责任', '信息披露', '附则'][i],
    'Chapter',
    'CONTAINS',
  ),
)
async function verify(browser, width, height) {
  const page = await browser.newPage({ viewport: { width, height } })
  page.setDefaultTimeout(4500)
  const errors = []
  page.on('pageerror', (err) => errors.push(String(err)))
  await page.addInitScript(() => {
    localStorage.setItem('fina_rag_token', 'mock')
    localStorage.setItem(
      'fina_rag_user',
      JSON.stringify({ username: 'admin', permissions: ['retrieve', 'import'] }),
    )
  })
  let disabled = false
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url()),
      p = url.pathname
    if (p.startsWith('/api/graph/')) {
      const headers = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*' }
      if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers })
      if (disabled)
        return route.fulfill({ status: 503, headers, json: { detail: '知识图谱尚未启用' } })
      const key = url.searchParams.get('key')
      const json = p.endsWith('/search')
        ? {
            items: url.searchParams.get('q')
              ? [article]
              : [doc, { ...doc, key: 'doc2', doc_id: '2', title: '保险法.pdf' }],
          }
        : key === 'doc'
          ? { center: doc, neighbors: chapters, more: !Number(url.searchParams.get('offset')) }
          : key === 'a'
            ? { center: article, neighbors: links }
            : { center: links[3].node, neighbors: [], content: '测试文本原文' }
      return route.fulfill({ headers, json })
    }
    if (url.origin !== origin) return route.abort()
    return route.fulfill({
      path: path.join(
        'app/dist',
        p.startsWith('/assets/') ? 'assets/' + path.basename(p) : 'index.html',
      ),
    })
  })
  await page.goto(origin + '/graph')
  await page.locator('.satellite').first().waitFor()
  await page.screenshot({ path: 'node_checks/results/graph-' + width + '.png' })
  await page.getByLabel('下一组').click()
  await page.getByLabel('上一组').click()
  await page.getByRole('button', { name: '保险', exact: true }).click()
  await page.getByLabel('搜索图谱').fill('第三十七条')
  await page.getByLabel('搜索图谱').press('Enter')
  await page.getByRole('heading', { name: '第三十七条' }).waitFor()
  await page.screenshot({ path: 'node_checks/results/article-' + width + '.png', fullPage: true })
  await page.getByLabel('放大').click()
  await page.getByLabel('复位').click()
  await page.getByLabel('展开文本块 23').click()
  await page.getByText('测试文本原文').waitFor()
  await page.getByRole('button', { name: '返回' }).click()
  await page.getByRole('heading', { name: '第三十七条' }).waitFor()
  assert.equal(
    await page.evaluate(() =>
      [document.documentElement, ...document.querySelectorAll('header,main,.workspace')].some(
        (s) => s.scrollWidth > s.clientWidth + 1,
      ),
    ),
    false,
  )
  disabled = true
  await page.getByRole('button', { name: '全部' }).click()
  await page.getByText('知识图谱尚未启用').waitFor()
  assert.deepEqual(errors, [])
  await page.close()
  console.log('PASS', width)
}
;(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true })
  try {
    for (const width of [1366, 390, 320]) await verify(browser, width, 850)
  } finally {
    await browser.close()
  }
})().catch((err) => {
  console.error(err)
  process.exitCode = 1
})
