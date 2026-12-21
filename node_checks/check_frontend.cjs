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
            content: '以下是模拟回答。',
            citations: [{ title: files[1], source: 'local', score: 0.956, chunk_index: 8 }],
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
      [document.documentElement, ...document.querySelectorAll('main, .panel, .history')].some(
        (s) => s.scrollWidth > s.clientWidth + 1,
      ),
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
  if (width < 800) await button('历史会话').click()
  await page.locator('.session-name').nth(1).click()
  await page.locator('.citation').waitFor()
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
