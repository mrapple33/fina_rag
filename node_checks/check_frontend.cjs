// 从项目根运行。使用本地构建产物和模拟接口，不连接后端。
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const path = require('node:path')
const origin = 'http://127.0.0.1:5189'
const user = { user_id: 'demo', username: 'demo', permissions: ['login', 'retrieve', 'import'] }
const files = [
  '商业银行资本管理办法.pdf',
  '保险合同条款及费率管理规定.docx',
  '公司债券信息披露指引.md',
]
const tasks = files.map((file_name, i) => ({
  task_id: 'demo' + i,
  file_name,
  status: i === 2 ? 'failed' : 'completed',
  created_at: '2026-03-1' + (9 - i) + 'T10:38:00+08:00',
  stored_count: i === 2 ? 0 : 21 + i * 12,
  error: i === 2 ? '文件内容为空，请检查后重新上传。' : null,
}))
const events =
  [
    '保存上传文件',
    'MinerU 转换为 Markdown',
    '处理图片与表格',
    '判定金融领域',
    '文档切块',
    '向量化并入库',
  ]
    .map(
      (label, i) =>
        'event: node\ndata: ' +
        JSON.stringify({ name: 'n' + i, label, status: 'done', elapsed: i + 0.12 }) +
        '\n\n',
    )
    .join('') + 'event: done\ndata: {"stored_count":21}\n\n'
const sessions = ['商业银行资本充足率要求', '保险合同的免责条款', '公司债券信息披露'].map(
  (title, i) => ({ title, session_id: String(i) }),
)
async function verify(browser, width, height) {
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 1 })
  page.setDefaultTimeout(4500)
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  page.on('console', (msg) => {
    if (msg.type() === 'error') errors.push(msg.text())
  })
  let replays = 0
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url())
    const p = url.pathname
    if (p.startsWith('/api/')) {
      const headers = {
        'access-control-allow-origin': '*',
        'access-control-allow-headers': '*',
        'access-control-allow-methods': 'GET,POST,OPTIONS',
      }
      if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers })
      if (p.endsWith('/events')) {
        replays++
        return route.fulfill({ headers, contentType: 'text/event-stream', body: events })
      }
      const stubs = {
        '/api/auth/options': { mock_permissions: false },
        '/api/auth/login': { token: 'mock', user },
        '/api/ingest/tasks': tasks,
        '/api/chat/sessions': sessions,
        '/api/ingest/upload': { task_id: 'mock-new', file_name: '模拟.md' },
        '/api/chat/sessions/0/messages': [],
        '/api/chat/sessions/1/messages': [
          { id: '1', role: 'user', content: '保险合同的免责条款有哪些？' },
          {
            id: '2',
            role: 'assistant',
            content: [
              '## 免责条款对照',
              '这份示例合同列出 **两类情形**，具体以签署的合同为准。[1]',
              '',
              '| 情形 | 适用条款 | 核对材料 |',
              '| --- | --- | --- |',
              '| 赛事活动 | 第八条 | 赛事类型与时间 |',
              '| 特殊职业 | 第九条 | 职业类别清单 |',
              '',
              '> 先核对保单版本，再查看附加约定。',
            ].join('\n'),
            citations: [
              { title: files[1], source: 'local', score: 0.956, chunk_index: 8, primary: true },
            ],
            trace: {
              branch: 'generate',
              kept: 1,
              recall: { hybrid: 1, hyde: 1, web: 1 },
              web_enabled: true,
              domains: ['insurance'],
              rewritten_query: '保险合同的免责条款有哪些？',
              fused: [{ chunk_id: '1', score: 0.03 }],
              reranked: [
                { title: files[1], source: 'local', score: 0.956, ranking_score: 1.036 },
                { title: '网络示例', source: 'web', score: 0.97, ranking_score: null },
              ],
            },
          },
        ],
      }
      if (!(p in stubs)) errors.push('未模拟接口 ' + p)
      return route.fulfill({ headers, json: stubs[p] ?? {} })
    }
    if (url.origin !== origin) return route.abort()
    const file = p.startsWith('/assets/') ? 'assets/' + path.basename(p) : 'index.html'
    return route.fulfill({ path: path.join('app/dist', file) })
  })
  async function shot(name) {
    await page.waitForTimeout(140)
    const overflow = await page.evaluate(() =>
      [
        document.documentElement,
        ...document.querySelectorAll('main, .panel, .history, .messages'),
      ].some((s) => s.scrollWidth > s.clientWidth + 1),
    )
    assert.ok(!overflow, name + ' 横向溢出')
    await page.screenshot({ path: 'node_checks/results/' + name + '-' + width + '.png' })
  }
  const button = (name) => page.getByRole('button', { name, exact: true }).first()
  await page.goto(origin + '/login')
  await page.getByPlaceholder('请输入用户名').fill('demo')
  await shot('login')
  await page.getByPlaceholder('请输入密码').fill('mock')
  await button('登录').click()
  await page.locator('.welcome').waitFor()
  await page.locator('.session').first().waitFor({ state: 'attached' })
  await shot('chat')
  await page.locator('.examples button').first().click()
  assert.ok(await page.locator('textarea').inputValue())
  // 分两次释放 SSE 数据，检查流未结束时就能看到排版，以及关闭前最后一帧。
  await page.evaluate(() => {
    const original = window.fetch
    window.fetch = (url, init) => {
      if (!String(url).endsWith('/api/chat/stream')) return original(url, init)
      const body = new ReadableStream({
        start(controller) {
          function send(event, data) {
            const frame = 'event: ' + event + '\ndata: ' + JSON.stringify(data) + '\n\n'
            controller.enqueue(new TextEncoder().encode(frame))
          }
          send('token', { text: '### 流式回答\n\n**起存' })
          send('token', { text: '金额** [1]\n\n- 测试条目\n' })
          window.finishAnswer = () => {
            send('token', { text: '\n```txt\n模拟代码\n```\n\n[示例](https://example.org)\n\n' })
            send('token', {
              text: '<b>原文</b> ![图](https://example.org/1.png) [非网页](file:///demo)\n\n`尾段`',
            })
            send('done', { session_id: '0' })
            controller.close()
          }
        },
      })
      return Promise.resolve(
        new Response(body, { headers: { 'content-type': 'text/event-stream' } }),
      )
    }
  })
  await page.locator('textarea').fill('**原始问题**')
  await button('发送').click()
  await page.locator('.answer.streaming strong').waitFor()
  assert.equal(await page.locator('.user .bubble').textContent(), '**原始问题**')
  assert.equal(await page.locator('.answer li').textContent(), '测试条目')
  await page.evaluate(() => window.finishAnswer())
  await page.locator('.answer:not(.streaming) pre code').waitFor()
  assert.equal(await page.locator('.answer code').last().textContent(), '尾段')
  assert.equal(await page.locator('.answer img, .answer b').count(), 0)
  assert.match(await page.locator('.answer').textContent(), /<b>原文<\/b>/)
  assert.equal(await page.locator('.answer a').count(), 1)
  assert.equal(await page.locator('.answer a').getAttribute('rel'), 'noopener noreferrer')
  if (width < 800) await button('历史会话').click()
  await page.locator('.session-name').nth(1).click()
  await page.locator('.citation').waitFor()
  assert.equal(await page.locator('.answer tbody tr').count(), 2)
  assert.equal(await page.locator('.answer h2').textContent(), '免责条款对照')
  assert.equal(await page.locator('.answer blockquote').count(), 1)
  assert.match(await page.locator('.citation').textContent(), /主要依据/)
  await shot('answer')
  await page.locator('.trace summary').click()
  assert.match(await page.locator('.boost').textContent(), /1.0360/)
  assert.match(await page.locator('.trace li').last().textContent(), /已过滤/)
  await page.getByRole('link', { name: '文档导入' }).click()
  await button('查看流程').waitFor()
  assert.equal(replays, 0)
  await button('查看流程').click()
  await page.locator('.flow').waitFor()
  assert.equal(replays, 1)
  await shot('import')
  await button('隐藏流程').click()
  assert.equal(await page.locator('.flow').count(), 0)
  assert.equal(await page.locator('.error').count(), 1)
  await page.reload()
  await button('显示流程').waitFor()
  await page.locator('article').first().waitFor()
  assert.equal(await page.locator('.action').count(), 0)
  assert.equal(replays, 1)
  await button('显示流程').click()
  await button('查看流程').click()
  await page.locator('.flow').waitFor()
  await button('收起').click()
  assert.equal(await page.locator('.flow').count(), 0)
  await button('隐藏流程').click()
  await page.locator('input[type=file]').setInputFiles({
    name: '模拟.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from('示例'),
  })
  await page.locator('article').first().getByText('模拟.md').waitFor()
  await page.locator('article').first().getByText('已完成').waitFor()
  assert.equal(await page.locator('.flow').count(), 0)
  await button('显示流程').click()
  assert.equal(await page.locator('article').first().locator('li').count(), 6)
  assert.equal(replays, 3)
  await button('账号与权限').click()
  await page.getByText('退出登录').click()
  await page.getByPlaceholder('请输入用户名').waitFor()
  await page.getByRole('tab', { name: '创建用户' }).click()
  await page.getByPlaceholder('至少 3 个字符').waitFor()
  assert.deepEqual(errors, [])
  await page.close()
  console.log('PASS', width, height)
}
;(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true })
  try {
    await verify(browser, 1366, 850)
    await verify(browser, 390, 844)
  } finally {
    await browser.close()
  }
})().catch((err) => {
  console.error(err)
  process.exitCode = 1
})
