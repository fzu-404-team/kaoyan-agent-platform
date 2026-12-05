import { test, expect } from '@playwright/test'

const user = { id: 1, username: 'ui-browser', role: 'STUDENT', status: 1 }
const releaseId = 'rag-v1-internal-release'
const source = { id: 'source-one', title: '官方招生目录', url: 'https://gs.nau.edu.cn/', locator: '计算机学院招生目录', version: 'admissions-2027-v1', retrievedAt: '2026-10-23', excerpt: '招生资料原文摘要' }
const result = { outcome: 'COMPLETED', answer: '这是保留的回答正文。', explanationMode: 'ai', releaseId, references: [source] }
const conversations = [
  { id: 'short', title: '短标题', conditions: {} },
  { id: 'long', title: '请给出清华大学2027年计算机专业的招生信息，并帮助我整理接下来的复习计划和需要核对的资料', conditions: {} },
  { id: 'unbroken', title: 'LongUnbrokenConversationTitle'.repeat(5), conditions: {} },
  ...Array.from({ length: 15 }, (_, index) => ({ id: `other-${index}`, title: `其他会话 ${index}`, conditions: {} }))
]

test.beforeEach(async ({ page }) => {
  await page.addInitScript(value => { localStorage.setItem('token', 'ui-test-token'); localStorage.setItem('userInfo', JSON.stringify(value)) }, user)
})

test('conversation rows stay equal, truncate titles and preserve accessible selection', async ({ page }, info) => {
  await page.route('http://127.0.0.1:4173/api/**', async route => {
    const path = new URL(route.request().url()).pathname
    const current = conversations.find(item => path.includes(`/conversations/${item.id}/`)) || conversations[0]
    const data = path.endsWith('/users/me') ? user : path === '/api/conversations' ? { list: conversations, total: conversations.length }
      : path.endsWith('/messages') ? { conversation: current, list: [], total: 0 } : { list: [], total: 0 }
    await route.fulfill({ json: { code: 0, message: 'ok', data } })
  })
  await page.goto('/tasks?conversationId=short')
  const mobile = info.project.name === 'mobile'
  if (mobile) await page.getByRole('button', { name: '会话', exact: true }).click()
  const list = mobile ? page.getByRole('dialog', { name: '会话', exact: true }) : page.locator('.conversation-list')
  const rows = list.locator('.conversation')
  await expect(rows).toHaveCount(conversations.length)
  const dimensions = await rows.evaluateAll(nodes => nodes.map(node => {
    const style = getComputedStyle(node), rect = node.getBoundingClientRect()
    return { width: rect.width, height: rect.height, whiteSpace: style.whiteSpace, overflow: style.overflow, ellipsis: style.textOverflow }
  }))
  for (const row of dimensions) expect(row).toEqual({ width: dimensions[0]!.width, height: 44, whiteSpace: 'nowrap', overflow: 'hidden', ellipsis: 'ellipsis' })
  for (const item of conversations.slice(0, 3)) {
    const button = list.getByRole('button', { name: item.title, exact: true })
    await expect(button).toHaveAttribute('title', item.title)
  }
  const long = list.getByRole('button', { name: conversations[1]!.title, exact: true })
  expect(await long.evaluate(node => node.scrollWidth > node.clientWidth)).toBe(true)
  await long.click()
  await expect(page).toHaveURL(/conversationId=long/)
  if (mobile) await page.getByRole('button', { name: '会话', exact: true }).click()
  await expect(list.getByRole('button', { name: conversations[1]!.title, exact: true })).toHaveClass(/active/)
  await expect(list.getByRole('button', { name: conversations[1]!.title, exact: true })).toHaveAttribute('aria-current', 'true')
  await expect(list.getByRole('button', { name: conversations[1]!.title, exact: true })).toBeInViewport()
  await expect(list.getByRole('button', { name: '短标题', exact: true })).not.toHaveClass(/active/)
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false)
  await page.screenshot({ path: info.outputPath('conversation-titles.png'), fullPage: true, animations: 'disabled' })
})

test('chat and saved history retain attempts and show collapsed sources without internal metadata', async ({ page }, info) => {
  const attempts = [
    { taskId: 'internal-failed-id', attemptNo: 1, status: 'FAILED', version: 1, errorMessage: '本次生成失败，请重试' },
    { taskId: 'internal-cancelled-id', attemptNo: 2, status: 'CANCELLED', version: 2 },
    { taskId: 'internal-success-id', attemptNo: 3, status: 'SUCCESS', version: 3, result }
  ]
  await page.route('http://127.0.0.1:4173/api/**', async route => {
    const path = new URL(route.request().url()).pathname
    const data = path.endsWith('/users/me') ? user : path === '/api/conversations' ? { list: [conversations[0]], total: 1 }
      : path.endsWith('/messages') ? { conversation: conversations[0], total: 1, list: [{ id: 'message-one', sequenceNo: 1, content: '请查询资料', attempts }] }
      : path === '/api/tasks' ? { list: [{ id: 'internal-success-id', taskType: 'CHAT', status: 'SUCCESS', createdAt: '2026-10-23', releaseId, resultPayload: result }], total: 1 }
      : { list: [], total: 0 }
    await route.fulfill({ json: { code: 0, message: 'ok', data } })
  })
  await page.goto('/tasks?conversationId=short')
  await expect(page.locator('.assistant-message')).toHaveCount(3)
  await expect(page.getByText('本次生成失败，请重试', { exact: true })).toBeVisible()
  await expect(page.getByText('已停止生成', { exact: true })).toBeVisible()
  const messages = page.locator('.messages')
  await expect(messages.getByText(result.answer, { exact: true })).toBeVisible()
  await expect(messages.getByRole('navigation', { name: '相关页面' })).toHaveCount(0)
  await expect(messages.getByRole('link', { name: source.title })).toHaveCount(0)
  await expect(messages).not.toContainText(source.version)
  await expect(messages.getByText('依据来源（1）', { exact: true })).toBeVisible()
  await expect(messages.getByText(source.locator, { exact: true })).not.toBeVisible()
  await expect(messages).not.toContainText(/尝试\s*\d|任务编号|rag-v1-|已完成|AI解释|规则 \/ 来源摘要|internal-.*-id/)
  await expect(messages.locator('.meta')).toHaveCount(0)
  await page.screenshot({ path: info.outputPath('simplified-results.png'), fullPage: true, animations: 'disabled' })
  await page.goto('/tasks/history')
  await page.getByRole('button', { name: '查看', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '历史结果' })
  await expect(dialog).toContainText(result.answer)
  await expect(dialog.getByRole('navigation', { name: '相关页面' })).toHaveCount(0)
  await dialog.getByText('依据来源（1）', { exact: true }).click()
  await expect(dialog.getByText(source.title, { exact: true })).toBeVisible()
  await expect(dialog.getByText(source.locator, { exact: true })).toBeVisible()
  await expect(dialog.getByRole('link', { name: source.title })).toHaveCount(0)
  await expect(dialog).not.toContainText(source.version)
  await expect(dialog).not.toContainText(/任务编号|rag-v1-|已完成|AI解释|internal-success-id/)
})

test('saved resource links use internal pages and exact candidate names', async ({ page }) => {
  const candidate = {
    programId: 'program-one', school: '南京审计大学', college: '计算机学院', major: '计算机科学与技术',
    majorCode: '081200', year: 2027, degreeType: 'academic', region: '江苏', studyMode: 'full_time',
    examSubjects: ['408'], matchedConditions: [], pendingChecks: [], sourceIds: [], explanation: '',
  }
  const resultPayload = {
    ...result, resolvedTaskType: 'CHAT',
    candidates: [candidate, { ...candidate, programId: 'program-two', school: '南京审计大学（分校）' }],
    resourceLinks: [
      { type: 'document', id: 18, title: '队列讲义' },
      { type: 'question', id: '19', title: '循环队列' },
      { type: 'school', id: '20', title: candidate.school },
      { type: 'school', id: 0, title: '无效院校' },
      { type: 'school', id: '../documents', title: '非法路径' },
    ],
  }
  const question = {
    id: 19, subject: '数据结构', content: '循环队列如何区分队空与队满？',
    optionA: '选项一', optionB: '选项二', optionC: '选项三', optionD: '选项四',
    answer: 'B', analysis: '这是一段不应显示的解析。',
  }
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname
    const data = path.endsWith('/users/me') ? user
      : path === '/api/tasks' ? { total: 1, list: [{ id: 'linked-task', taskType: 'CHAT', status: 'SUCCESS', resultPayload }] }
      : path === '/api/questions/19' ? question : { list: [], total: 0 }
    await route.fulfill({ json: { code: 0, message: 'ok', data } })
  })
  await page.goto('/tasks/history')
  await page.getByRole('button', { name: '查看', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '历史结果' })
  const links = dialog.getByRole('navigation', { name: '相关页面' })
  await expect(links.getByRole('link')).toHaveCount(3)
  await expect(links.getByRole('link', { name: '在备考资料中查看《队列讲义》', exact: true })).toHaveAttribute('href', '/documents?documentId=18')
  const questionLink = links.getByRole('link', { name: '在题库中查看：循环队列', exact: true })
  await expect(questionLink).toHaveAttribute('href', '/practice?questionId=19')
  await expect(links.getByRole('link', { name: '查看院校详情：南京审计大学', exact: true })).toHaveAttribute('href', '/schools/20')
  const cards = dialog.locator('.program')
  await expect(cards.filter({ has: page.getByRole('heading', { name: candidate.school, exact: true }) })
    .getByRole('link', { name: '院校详情', exact: true })).toHaveAttribute('href', '/schools/20')
  await expect(cards.filter({ has: page.getByRole('heading', { name: '南京审计大学（分校）', exact: true }) })
    .getByRole('link', { name: '院校详情', exact: true })).toHaveCount(0)
  await expect(dialog.getByText(source.locator, { exact: true })).not.toBeVisible()
  await questionLink.click()
  await expect(page).toHaveURL('/practice?questionId=19')
  const preview = page.getByRole('dialog', { name: '题目（未作答不展示答案）' })
  await expect(preview).toContainText(question.content)
  await expect(preview).toContainText(question.optionD)
  await expect(preview).not.toContainText(question.analysis)
  await expect(preview).not.toContainText(/答案\s*[：:]\s*B/)
})

for (const scenario of [
  { outcome: 'NEEDS_INPUT', explanationMode: 'rules', label: '需补充条件' },
  { outcome: 'UNSUPPORTED', explanationMode: 'rules', label: '资料未覆盖' },
  { outcome: 'COMPLETED', explanationMode: 'fallback', label: 'AI解释暂不可用，已保留资料与规则结果。' }
]) {
  test(`retain necessary outcome and fallback notice: ${scenario.outcome}/${scenario.explanationMode}`, async ({ page }) => {
    await page.route('http://127.0.0.1:4173/api/**', async route => {
      const path = new URL(route.request().url()).pathname
      const data = path.endsWith('/users/me') ? user : path === '/api/conversations' ? { list: [conversations[0]], total: 1 }
        : path.endsWith('/messages') ? { conversation: conversations[0], total: 1, list: [{ id: 'message-one', sequenceNo: 1, content: '查询', attempts: [{ taskId: 'task-one', attemptNo: 1, status: 'SUCCESS', version: 1, result: { ...result, ...scenario } }] }] }
        : { list: [], total: 0 }
      await route.fulfill({ json: { code: 0, message: 'ok', data } })
    })
    await page.goto('/tasks?conversationId=short')
    await expect(page.getByText(scenario.label, { exact: true })).toBeVisible()
    await expect(page.locator('.task-result')).not.toContainText(releaseId)
  })
}

test('knowledge answers show deduplicated sources and link only valid HTTPS web sources', async ({ page }) => {
  const standard = {
    ...source, id: 'web-rfc', title: '【IETF 官方标准 · 联网来源】RFC 9293',
    url: 'https://www.rfc-editor.org/rfc/rfc9293.html', version: 'live-web', excerpt: '检索摘要明细'
  }
  const old = { ...source, id: 'stats408-example', title: '无关考情标题', url: 'https://www.408os.cn/analysis' }
  const insecure = { ...standard, id: 'insecure', title: '仅 HTTP 的来源', url: 'http://www.rfc-editor.org/' }
  const malformed = { ...standard, id: 'malformed', title: '无效地址的来源', url: 'https://' }
  const results = [
    { ...result, outcome: 'COMPLETED', resolvedTaskType: 'KNOWLEDGE_QA', explanationMode: 'fallback',
      answer: '以下为来源摘要：\n无关考情正文', references: [old], notice: '旧引用校验未通过，已保留来源摘要。' },
    { ...result, outcome: 'COMPLETED', resolvedTaskType: 'KNOWLEDGE_QA', explanationMode: 'fallback',
      answer: '本地资料覆盖不足，已降级为联网解答。\n\n客户端发送 SYN，服务端回复 SYN+ACK，客户端再回 ACK。',
      references: [standard, old],
      sections: [{ agent: 'KNOWLEDGE', outcome: 'COMPLETED', explanationMode: 'fallback', references: [standard, insecure, malformed] }],
      citationSupport: { status: 'SUPPORTED', checked: 1, supported: 1, ratio: 1 } },
    { ...result, outcome: 'COMPLETED', resolvedTaskType: 'CHAT', explanationMode: 'fallback',
      answer: '已联网补查。招生简章已发布。', references: [standard], notice: undefined }
  ]
  await page.route('http://127.0.0.1:4173/api/**', async route => {
    const path = new URL(route.request().url()).pathname
    const data = path.endsWith('/users/me') ? user : path === '/api/conversations' ? { list: [conversations[0]], total: 1 }
      : path.endsWith('/messages') ? { conversation: conversations[0], total: results.length, list: results.map((value, index) => ({
        id: `knowledge-${index}`, sequenceNo: index + 1, content: '请举例说明 TCP 三次握手',
        attempts: [{ taskId: `knowledge-task-${index}`, attemptNo: 1, status: 'SUCCESS', version: 1, result: value }]
      })) } : { list: [], total: 0 }
    await route.fulfill({ json: { code: 0, message: 'ok', data } })
  })
  await page.goto('/tasks?conversationId=short')
  await expect(page.getByText('此历史回答的资料不足，请重新提问以获取新的解答。')).toBeVisible()
  await expect(page.getByText('本地资料覆盖不足，已降级为联网解答。')).toBeVisible()
  await expect(page.getByText('客户端发送 SYN，服务端回复 SYN+ACK，客户端再回 ACK。')).toBeVisible()
  await expect(page.getByText('已联网补查。招生简章已发布。')).toBeVisible()
  await expect(page.getByText('AI解释暂不可用，已保留资料与规则结果。')).toHaveCount(0)
  const sources = page.locator('details').filter({ has: page.getByText('依据来源（4）', { exact: true }) })
  const webLink = sources.getByRole('link', { name: /RFC 9293/ })
  await expect(webLink).toHaveCount(0)
  await sources.locator('summary').click()
  await expect(webLink).toBeVisible()
  await expect(webLink).toHaveAttribute('href', standard.url)
  await expect(webLink).toHaveAttribute('target', '_blank')
  await expect(webLink).toHaveAttribute('rel', 'noopener noreferrer')
  await expect(sources.getByText('联网来源', { exact: true })).toHaveCount(3)
  for (const item of [old, insecure, malformed]) {
    await expect(sources.getByText(item.title, { exact: true })).toBeVisible()
    await expect(sources.getByRole('link', { name: item.title })).toHaveCount(0)
  }
  await expect(page.getByText(/查看依据|学习依据|逐条结论/)).toHaveCount(0)
  await expect(page.locator('a[href*="408os.cn"]')).toHaveCount(0)
  await expect(page.locator('.messages')).not.toContainText(/无关考情正文|检索摘要明细|引用支持度/)
})
