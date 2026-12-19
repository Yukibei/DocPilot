import { chromium } from '@playwright/test'

const base = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const browser = await chromium.launch({ headless: true })
const page = await browser.newPage({ viewport: { width: 1366, height: 768 } })
const problems = []
const apiCalls = []
let tasks = [
  { id: 'task-1', organization_id: 'org-1', actor_user_id: 'user-1', actor_display_name: '管理员', space_id: 'space-1', task_type: 'health_probe', status: 'running', stage: 'running', progress: 62, retry_count: 0, max_retries: 3, error_message: null, error_code: null, result: null, created_at: '2026-07-15T02:00:00Z', started_at: '2026-07-15T02:01:00Z', finished_at: null, can_cancel: false },
  { id: 'task-2', organization_id: 'org-1', actor_user_id: 'user-1', actor_display_name: '管理员', space_id: 'space-1', task_type: 'document_ai_edit', status: 'queued', stage: 'queued', progress: 0, retry_count: 0, max_retries: 3, error_message: null, error_code: null, result: null, created_at: '2026-07-15T01:00:00Z', started_at: null, finished_at: null, can_cancel: true },
]
let approvals = [
  { id: 'approval-1', organization_id: 'org-1', space_id: 'space-1', document_id: 'doc-1', document_version_id: 'version-1', document_title: '制动系统接口定义', version_number: 7, submitted_by_user_id: 'user-2', submitted_by_display_name: '周工', reviewed_by_user_id: null, status: 'pending', comment: null, submitted_at: '2026-07-15T02:06:00Z', decided_at: null },
]

page.on('pageerror', error => problems.push(`pageerror: ${error.message}`))
page.on('requestfailed', request => problems.push(`requestfailed: ${request.url()}`))
page.on('console', message => {
  if (message.type() === 'error' || message.type() === 'warning') {
    problems.push(`console ${message.type()}: ${message.text()}`)
  }
})
page.on('response', response => {
  if (response.status() >= 400) problems.push(`HTTP ${response.status()}: ${response.url()}`)
})

await page.route(`${base}/api/**`, async route => {
  const request = route.request()
  const pathname = new URL(request.url()).pathname
  const url = new URL(request.url())
  const method = request.method()
  apiCalls.push(`${method} ${url.pathname}${url.search}`)
  if (pathname === '/api/v2/auth/me' && method === 'GET') return route.fulfill({ json: {
    id: 'user-1', organization_id: 'org-1', email: 'admin@example.test', display_name: '管理员',
  } })
  if (pathname.endsWith('/users/user-1/permissions') && method === 'GET') {
    return route.fulfill({ json: { permissions: ['document.view', 'document.edit', 'approval.review'] } })
  }
  if (pathname === '/api/v2/spaces' && method === 'GET') return route.fulfill({ json: [
    { id: 'space-1', name: 'CR450 项目组', kind: 'project', role: 'manager' },
  ] })
  if (pathname === '/api/v2/tasks' && method === 'GET') {
    const status = url.searchParams.get('status')
    const items = status ? tasks.filter(item => item.status === status) : tasks
    return route.fulfill({ json: { items, total: items.length, page: 1, page_size: 20 } })
  }
  if (pathname === '/api/v2/tasks/task-2/cancel' && method === 'POST') {
    tasks = tasks.map(item => item.id === 'task-2' ? { ...item, status: 'cancelled', can_cancel: false } : item)
    return route.fulfill({ json: null })
  }
  if (pathname === '/api/v2/approvals' && method === 'GET') {
    const status = url.searchParams.get('status')
    const items = status ? approvals.filter(item => item.status === status) : approvals
    return route.fulfill({ json: { items, total: items.length, page: 1, page_size: 20 } })
  }
  if (pathname === '/api/v2/approvals/approval-1/approve' && method === 'POST') {
    approvals = approvals.map(item => item.id === 'approval-1' ? { ...item, status: 'approved', comment: '同意发布' } : item)
    return route.fulfill({ json: approvals[0] })
  }
  return route.fulfill({ status: 501, json: { detail: `未声明 API：${method} ${pathname}` } })
})

try {
  await page.goto(`${base}/app/tasks`)
  await page.getByRole('heading', { name: '编辑任务', exact: true }).waitFor({ timeout: 5_000 })
  if (await page.getByTestId('nav-tasks').getAttribute('aria-current') !== 'page') {
    throw new Error('编辑任务导航未显示选中态')
  }
  await page.getByTestId('operations-filters').waitFor()
  await page.getByTestId('operations-table').waitFor()
  await page.getByTestId('operations-detail').waitFor()
  await page.getByTestId('operation-row-task-1').getByText('health_probe', { exact: true }).waitFor()
  if (!apiCalls.some(call => call.includes('GET /api/v2/tasks?') && call.includes('space_id=space-1'))) throw new Error('任务查询未携带当前空间')
  await page.getByRole('button', { name: '排队 1' }).click()
  await page.getByTestId('operation-row-task-2').getByText('document_ai_edit', { exact: true }).waitFor()
  await page.getByTestId('operation-row-task-2').click()
  await page.getByRole('button', { name: '取消任务' }).click()
  await page.getByText('暂无任务', { exact: true }).waitFor()
  await page.getByRole('button', { name: /^全部/ }).click()
  await page.screenshot({ path: '../logs/operations-tasks.png', fullPage: false })

  await page.goto(`${base}/app/approvals`)
  await page.getByRole('heading', { name: '审批中心', exact: true }).waitFor({ timeout: 5_000 })
  if (await page.getByTestId('nav-approvals').getAttribute('aria-current') !== 'page') {
    throw new Error('审批中心导航未显示选中态')
  }
  await page.getByTestId('operation-row-approval-1').getByText('制动系统接口定义', { exact: true }).waitFor()
  await page.getByTestId('operation-row-approval-1').click()
  await page.getByRole('button', { name: '通过审批' }).click()
  await page.getByText('暂无审批记录', { exact: true }).waitFor()
  await page.screenshot({ path: '../logs/operations-approvals.png', fullPage: false })

  await page.goto(`${base}/403`)
  await page.getByText('403', { exact: true }).waitFor()
  if (await page.locator('.system-card').count() !== 0) throw new Error('403 页面仍使用居中通用卡片')
  await page.getByRole('link', { name: '返回工作台' }).waitFor()
  await page.waitForTimeout(300)
  await page.screenshot({ path: '../logs/system-403.png', fullPage: false })

  await page.goto(`${base}/missing-page`)
  await page.getByText('404', { exact: true }).waitFor()
  if (await page.locator('.system-card').count() !== 0) throw new Error('404 页面仍使用居中通用卡片')
  await page.getByRole('link', { name: '返回工作台' }).waitFor()
  await page.waitForTimeout(300)
  await page.screenshot({ path: '../logs/system-404.png', fullPage: false })

  await page.setViewportSize({ width: 768, height: 720 })
  await page.goto(`${base}/app/tasks`)
  await page.getByRole('heading', { name: '编辑任务', exact: true }).waitFor()
  if (!await page.getByTestId('nav-tasks').locator('.anticon').isVisible()) throw new Error('窄屏顶部导航图标被错误隐藏')
  if (!await page.locator('.product-mark > .anticon').isVisible()) throw new Error('窄屏品牌图标被错误隐藏')
  if (!await page.locator('.user-menu-button .ant-avatar').isVisible()) throw new Error('窄屏用户头像被错误隐藏')
  const narrowLayout = await page.evaluate(() => {
    const table = document.querySelector('.operations-table')
    const detail = document.querySelector('.operations-detail-panel')
    if (!(table instanceof HTMLElement) || !(detail instanceof HTMLElement)) throw new Error('窄屏业务页面关键区域缺失')
    return {
      overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      detailTop: detail.getBoundingClientRect().top,
      tableBottom: table.getBoundingClientRect().bottom,
    }
  })
  if (narrowLayout.overflow) throw new Error('768×720 业务页面存在页面级横向溢出')
  if (narrowLayout.detailTop < narrowLayout.tableBottom) throw new Error('窄屏详情面板未移动到表格下方')
  await page.waitForTimeout(300)
  await page.screenshot({ path: '../logs/operations-tasks-narrow.png', fullPage: false })

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
  if (overflow) throw new Error('1366×768 业务页面存在横向溢出')
  if (problems.length > 0) throw new Error(problems.join('\n'))
} finally {
  await browser.close()
}

console.log('[OK] operations pages')
