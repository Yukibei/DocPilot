import { chromium } from '@playwright/test'
import { readFile } from 'node:fs/promises'

const base = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'

async function verifyEnterpriseRouteBoundary() {
  const routerSource = await readFile('src/app/router.tsx', 'utf8')
  const forbiddenStaticImports = [
    "import EnterpriseShell from './layout/EnterpriseShell'",
    "import DashboardPage from '../features/dashboard/DashboardPage'",
    "import { SpaceProvider } from '../features/spaces/SpaceProvider'",
  ]
  if (forbiddenStaticImports.some(source => routerSource.includes(source))) {
    throw new Error('router.tsx 仍静态导入企业壳层、空间上下文或工作台')
  }
  const requiredDynamicImports = [
    "import('./layout/EnterpriseRoute')",
    "import('../features/dashboard/DashboardPage')",
  ]
  if (requiredDynamicImports.some(source => !routerSource.includes(source))) {
    throw new Error('企业壳层与工作台必须通过路由 lazy 动态加载')
  }
}
const fullSummary = {
  recent_documents: [{
    document_id: 'doc-1', space_id: 'space-1', title: '司机室台柜技术条件',
    version_number: 6, modified_by_user_id: 'user-1', modified_by_display_name: '王工',
    modified_at: '2026-07-13T08:00:00Z', last_action: '跨文档复制 · 第 3 章资质条款', state: 'edited',
  }],
  pending_approvals: [{
    approval_id: 'approval-1', document_id: 'doc-2', document_title: '立项说明书',
    submitted_by_display_name: '周宁', submitted_at: '2026-07-13T07:00:00Z',
    change_summary: '润色评审结论',
  }],
  editing_tasks: [
    {
      task_id: 'task-1', space_id: 'space-1', task_type: 'document_ai_edit',
      display_title: '边聊边改 · 补充交付范围说明', status: 'running', stage: 'running', progress: 62,
    },
    {
      task_id: 'task-2', space_id: 'space-1', task_type: 'document_export',
      display_title: '导出验收清单 PDF 预览', status: 'failed', stage: 'failed', progress: 88,
    },
  ],
  favorite_spaces: [],
  notifications: [{ notification_id: 'notice-1', title: '联调窗口调整至 16:00', created_at: '2026-07-13T06:00:00Z' }],
  activity_stats: { weekly_edits: 14, weekly_documents: 5, polish_count: 7, copy_count: 9 },
}

async function createPage(browser, permissions, summaryMode = 'success') {
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } })
  const problems = []
  page.on('pageerror', error => problems.push(`pageerror: ${error.message}`))
  page.on('requestfailed', request => problems.push(`requestfailed: ${request.url()}`))
  page.on('console', message => {
    const expectedSummaryFailure = summaryMode === 'failure'
      && message.text().includes('status of 500 (Internal Server Error)')
    if ((message.type() === 'error' || message.type() === 'warning') && !expectedSummaryFailure) {
      problems.push(`console ${message.type()}: ${message.text()}`)
    }
  })
  page.on('response', response => {
    const expectedFailure = summaryMode === 'failure' && response.status() === 500
      && new URL(response.url()).pathname === '/api/v2/dashboard/summary'
    if (response.status() >= 400 && !expectedFailure) problems.push(`HTTP ${response.status()}: ${response.url()}`)
  })
  await page.route(`${base}/api/**`, async route => {
    const request = route.request()
    const pathname = new URL(request.url()).pathname
    const method = request.method()
    if (pathname === '/api/v2/auth/me' && method === 'GET') return route.fulfill({ json: {
      id: 'user-1', organization_id: 'org-1', email: 'driver@example.test', display_name: '王工',
    } })
    if (pathname.endsWith('/users/user-1/permissions') && method === 'GET') return route.fulfill({ json: { permissions } })
    if (pathname === '/api/v2/spaces' && method === 'GET') return route.fulfill({ json: [
      { id: 'space-1', name: 'CR450 项目组', kind: 'project', role: 'manager' },
    ] })
    if (pathname === '/api/v2/dashboard/summary' && method === 'GET') {
      if (summaryMode === 'failure') return route.fulfill({ status: 500, json: { detail: '汇总服务故障' } })
      await new Promise(resolve => setTimeout(resolve, 150))
      return route.fulfill({ json: fullSummary })
    }
    if (pathname === '/api/v2/tasks' && method === 'GET') {
      return route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 20 } })
    }
    if (pathname === '/api/v2/approvals' && method === 'GET') {
      return route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 20 } })
    }
    return route.fulfill({ status: 501, json: { detail: `未声明 API：${method} ${pathname}` } })
  })
  return { page, problems }
}

const browser = await chromium.launch({ headless: true })
try {
  await verifyEnterpriseRouteBoundary()
  const ordinary = await createPage(browser, ['document.view', 'document.edit'])
  await ordinary.page.goto(`${base}/app/dashboard`)
  await ordinary.page.getByTestId('dashboard-loading').waitFor({ timeout: 5_000 })
  await ordinary.page.getByTestId('dashboard-status-strip').waitFor({ timeout: 5_000 })
  await ordinary.page.getByTestId('dashboard-recent-documents').waitFor({ timeout: 5_000 })
  await ordinary.page.getByTestId('dashboard-action-rail').waitFor({ timeout: 5_000 })
  await ordinary.page.getByText('司机室台柜技术条件', { exact: true }).waitFor()
  await ordinary.page.getByText('边聊边改 · 补充交付范围说明', { exact: true }).waitFor()
  await ordinary.page.getByText('运行中 · 62%', { exact: true }).waitFor()
  await ordinary.page.getByText('失败 · 88%', { exact: true }).waitFor()
  await ordinary.page.getByText('本周边聊边改', { exact: true }).waitFor()
  await ordinary.page.locator('.dashboard-quickstart').waitFor()
  if (await ordinary.page.locator('.dashboard-card').count() !== 0) throw new Error('新版工作台仍使用通用卡片堆叠')
  if (await ordinary.page.getByText('演示样例', { exact: true }).count() !== 0) {
    throw new Error('工作台不应展示演示样例标记')
  }
  await ordinary.page.waitForTimeout(300)
  await ordinary.page.screenshot({ path: '../logs/dashboard-workspace.png', fullPage: false })
  if (await ordinary.page.getByTestId('nav-approvals').count() !== 1) throw new Error('审批中心导航应固定展示')
  if (await ordinary.page.getByTestId('nav-tasks').count() !== 1) throw new Error('编辑任务导航缺失')
  if (await ordinary.page.getByTestId('app-header').count() !== 1
    || await ordinary.page.getByTestId('app-navigation').count() !== 1) throw new Error('企业顶部栏或顶部导航缺失')
  if (await ordinary.page.getByTestId('app-sidebar').count() !== 0) throw new Error('四项功能迁移到顶部后仍渲染侧栏')
  await ordinary.page.getByTestId('space-switcher').getByText('当前空间', { exact: true }).waitFor()
  await ordinary.page.getByTestId('space-switcher').getByText('CR450 项目组', { exact: true }).waitFor()
  const dashboardNavigation = ordinary.page.getByTestId('nav-dashboard')
  if (await dashboardNavigation.getAttribute('aria-current') !== 'page') throw new Error('工作台顶部导航未显示选中态')
  // Logo 应可回到工作台
  if (await ordinary.page.locator('a.product-mark[href="/app/dashboard"]').count() !== 1) {
    throw new Error('顶部 Logo 未设置为返回工作台链接')
  }
  await ordinary.page.getByTestId('nav-tasks').click()
  await ordinary.page.waitForURL('**/app/tasks')
  await ordinary.page.waitForFunction(() => document.querySelector('[data-testid="nav-tasks"]')?.getAttribute('aria-current') === 'page')
  if (await ordinary.page.getByTestId('nav-tasks').getAttribute('aria-current') !== 'page') {
    throw new Error('编辑任务独立页面未显示顶部导航选中态')
  }
  await ordinary.page.getByTestId('nav-approvals').click()
  await ordinary.page.waitForURL('**/app/approvals')
  if (await ordinary.page.getByTestId('nav-approvals').getAttribute('aria-current') !== 'page') {
    throw new Error('审批中心独立页面未显示顶部导航选中态')
  }
  const overflow = await ordinary.page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
  if (overflow) throw new Error('1366×768 存在横向溢出')
  if (ordinary.problems.length > 0) throw new Error(ordinary.problems.join('\n'))
  await ordinary.page.close()

  const reviewer = await createPage(browser, ['document.view', 'approval.review'])
  await reviewer.page.goto(`${base}/app/dashboard`)
  await reviewer.page.getByTestId('nav-approvals').waitFor({ timeout: 5_000 })
  if (reviewer.problems.length > 0) throw new Error(reviewer.problems.join('\n'))
  await reviewer.page.close()

  const failed = await createPage(browser, ['document.view'], 'failure')
  await failed.page.goto(`${base}/app/dashboard`)
  await failed.page.getByText('工作台数据加载失败', { exact: false }).first().waitFor({ timeout: 5_000 })
  await failed.page.getByTestId('dashboard-recent-documents').getByText('加载失败', { exact: true }).waitFor()
  await failed.page.getByTestId('dashboard-action-rail').getByText('加载失败', { exact: true }).waitFor()
  if (failed.problems.length > 0) throw new Error(failed.problems.join('\n'))
  await failed.page.close()
} finally {
  await browser.close()
}

console.log('[OK] dashboard shell')
