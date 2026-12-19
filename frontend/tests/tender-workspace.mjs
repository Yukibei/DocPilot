import { chromium } from '@playwright/test'

const base = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const now = '2026-08-03T09:30:00Z'
let project = {
  id: 'project-1', title: '动车组零部件采购招标', original_filename: '招标文件正文.pdf',
  source_size_bytes: 12_345_678, status: 'review_required', progress: 98,
  page_count: 205, error_message: null, created_at: now, updated_at: now,
}
let chapters = [
  { id: 'chapter-3', chapter_number: 3, title: '评标办法', start_page: 55, end_page: 90, confidence: .98, confirmed: false },
  { id: 'chapter-9', chapter_number: 9, title: '投标文件格式', start_page: 153, end_page: 205, confidence: .96, confirmed: false },
]
let clauses = [{
  id: 'clause-1', clause_id: 'MUST-001', text: '投标文件必须按规定签字盖章，否则作废标处理。',
  category: 'qualification_hard', risk_level: 'critical', reason: '明确否决条件',
  page_number: 18, review_status: 'pending',
}]
let facts = [{
  id: 'fact-1', fact_key: 'bidder_name', label: '投标人名称', value: null,
  source_page: null, confirmed: false, placeholder: '【待填写：投标人名称】',
}]
let messages = [{ id: 'message-1', role: 'user', status: 'completed', content: '提取必须条款并整理第三章。', created_at: now }]
const events = [
  { id: 'event-1', sequence: 1, event_type: 'status', stage: 'preparing_source', progress: 5, title: '已建立解析任务上下文', detail: '源文件：招标文件正文.pdf', page_number: null, item_count: null, created_at: '2026-08-03T09:30:05Z' },
  { id: 'event-2', sequence: 2, event_type: 'progress', stage: 'extracting_pages', progress: 48, title: '已读取第 100/205 页', detail: null, page_number: 100, item_count: 100, created_at: '2026-08-03T09:31:05Z' },
  { id: 'event-3', sequence: 3, event_type: 'assistant', stage: 'review_required', progress: 98, title: '分析完成，等待人工复核', detail: '识别 51 条必须条款；第三章与第九章边界需要确认。', page_number: null, item_count: 51, created_at: '2026-08-03T09:32:05Z' },
]
const artifacts = [
  ['artifact-1', 'must_clauses_docx', '01_必须条款及废标风险汇编.docx', 18432],
  ['artifact-2', 'chapter_three_docx', '02_第三章评标办法.docx', 928614],
  ['artifact-3', 'bid_draft_docx', '03_投标文件编制稿.docx', 56231],
].map(([id, artifact_type, filename, size_bytes]) => ({ id, artifact_type, filename, size_bytes, qa_status: 'pending', version_number: 1, created_at: now }))

const browser = await chromium.launch({ headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const problems = []
  page.on('pageerror', error => problems.push(`pageerror: ${error.message}`))
  page.on('console', message => { if (message.type() === 'error') problems.push(`console: ${message.text()}`) })
  await page.route(`${base}/api/**`, async route => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    if (path === '/api/v2/auth/me') return route.fulfill({ json: { id: 'user-1', organization_id: 'org-1', email: 'qa@example.test', display_name: '招标专员' } })
    if (path.endsWith('/users/user-1/permissions')) return route.fulfill({ json: { permissions: ['document.view', 'document.edit', 'document.ai_edit'] } })
    if (path === '/api/v2/spaces') return route.fulfill({ json: [{ id: 'space-1', name: '动车组采购项目组', kind: 'project', role: 'manager' }] })
    if (path === '/api/v2/spaces/space-1/tenders' && request.method() === 'GET') return route.fulfill({ json: { items: [project], total: 1, page: 1, page_size: 50 } })
    const root = '/api/v2/spaces/space-1/tenders/project-1'
    if (path === root && request.method() === 'GET') return route.fulfill({ json: project })
    if (path === `${root}/events`) {
      const after = Number(url.searchParams.get('after_sequence') || 0)
      const items = events.filter(item => item.sequence > after)
      return route.fulfill({ json: { items, next_sequence: items.at(-1)?.sequence ?? after } })
    }
    if (path === `${root}/messages` && request.method() === 'GET') return route.fulfill({ json: messages })
    if (path === `${root}/messages` && request.method() === 'POST') {
      const body = request.postDataJSON()
      const item = { id: `message-${messages.length + 1}`, role: 'user', status: 'completed', content: body.content, created_at: '2026-08-03T09:35:00Z' }
      messages = [...messages, item]
      return route.fulfill({ status: 201, json: item })
    }
    if (path === `${root}/chapters` && request.method() === 'GET') return route.fulfill({ json: chapters })
    if (path.startsWith(`${root}/chapters/`) && request.method() === 'PATCH') {
      chapters = chapters.map(item => item.id === path.split('/').at(-1) ? { ...item, confirmed: true } : item)
      return route.fulfill({ json: chapters.find(item => item.id === path.split('/').at(-1)) })
    }
    if (path === `${root}/clauses` && request.method() === 'GET') return route.fulfill({ json: { items: clauses, total: clauses.length, page: 1, page_size: 100 } })
    if (path.startsWith(`${root}/clauses/`) && request.method() === 'PATCH') {
      clauses = clauses.map(item => ({ ...item, review_status: request.postDataJSON().review_status }))
      return route.fulfill({ json: clauses[0] })
    }
    if (path === `${root}/facts` && request.method() === 'GET') return route.fulfill({ json: facts })
    if (path.startsWith(`${root}/facts/`) && request.method() === 'PATCH') {
      const body = request.postDataJSON()
      facts = facts.map(item => ({ ...item, value: body.value, confirmed: true }))
      return route.fulfill({ json: facts[0] })
    }
    if (path === `${root}/artifacts`) return route.fulfill({ json: artifacts })
    if (path === `${root}/generate` && request.method() === 'POST') {
      project = { ...project, status: 'generating', progress: 10 }
      return route.fulfill({ status: 202, json: { id: 'task-2', status: 'queued', stage: 'queued', progress: 0 } })
    }
    return route.fulfill({ status: 501, json: { detail: `未声明 API：${request.method()} ${path}` } })
  })

  await page.goto(`${base}/app/tenders`)
  await page.getByTestId('tender-workspace-page').waitFor()
  await page.getByText('分析完成，等待人工复核', { exact: true }).waitFor()
  await page.getByPlaceholder('追加处理要求…').fill('完成复核后生成三份 Word')
  await page.getByTitle('发送要求').click()
  await page.getByText('完成复核后生成三份 Word', { exact: true }).waitFor()
  await page.getByTitle('确认章节边界').first().click()
  await page.getByTitle('确认章节边界').last().click()
  await page.getByTitle('确认条款').click()
  await page.locator('input[id^="fact-"]').fill('中车示例投标单位')
  await page.getByTitle('确认项目事实').click()
  await page.getByRole('button', { name: '成果 3' }).click()
  if (await page.getByTitle('下载文件').count() !== 3) throw new Error('三份成果下载入口未就绪')
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
  if (overflow) throw new Error('桌面视口存在横向溢出')
  await page.screenshot({ path: '../output/playwright/tender-workspace.png', fullPage: true })
  await page.reload()
  await page.getByText('动车组零部件采购招标', { exact: true }).first().waitFor()
  if (problems.length) throw new Error(problems.join('\n'))
} finally {
  await browser.close()
}

console.log('[OK] tender workspace')
