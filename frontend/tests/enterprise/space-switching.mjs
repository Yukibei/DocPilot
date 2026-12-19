import { chromium } from '@playwright/test'

const base = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const spaces = [
  { id: 'space-personal', name: '我的技术资料', kind: 'personal', role: 'editor' },
  { id: 'space-project', name: 'CR450 项目组', kind: 'project', role: 'manager' },
]
const summaries = {
  'space-personal': {
    recent_documents: [{
      document_id: 'doc-personal', space_id: 'space-personal', title: '个人空间线路图',
      version_number: 3, modified_by_user_id: 'user-1', modified_at: '2026-07-13T08:00:00Z',
    }],
    pending_approvals: [], editing_tasks: [], favorite_spaces: [], notifications: [],
  },
  'space-project': {
    recent_documents: [{
      document_id: 'doc-project', space_id: 'space-project', title: '项目空间联调记录',
      version_number: 8, modified_by_user_id: 'user-1', modified_at: '2026-07-13T09:00:00Z',
    }],
    pending_approvals: [], editing_tasks: [], favorite_spaces: [], notifications: [],
  },
}

function installHealthChecks(page, state) {
  page.on('pageerror', error => state.problems.push(`pageerror: ${error.message}`))
  page.on('requestfailed', request => state.problems.push(`requestfailed: ${request.url()}`))
  page.on('console', message => {
    const expectedPreferenceFailure = message.text().includes('status of 503 (Service Unavailable)')
    if ((message.type() === 'error' || message.type() === 'warning') && !expectedPreferenceFailure) {
      state.problems.push(`console ${message.type()}: ${message.text()}`)
    }
  })
  page.on('response', response => {
    const expectedSwitchFailure = response.status() === 503
      && new URL(response.url()).pathname.endsWith('/preferences/current-space')
    if (response.status() >= 400 && !expectedSwitchFailure) {
      state.problems.push(`HTTP ${response.status()}: ${response.url()}`)
    }
  })
}

const browser = await chromium.launch({ headless: true })
const page = await browser.newPage({ viewport: { width: 1366, height: 768 } })
const state = { problems: [], preferenceBodies: [], summarySpaces: [], failNextSwitch: true }
installHealthChecks(page, state)

await page.route(`${base}/api/**`, async route => {
  const request = route.request()
  const pathname = new URL(request.url()).pathname
  const method = request.method()
  if (pathname === '/api/v2/auth/me' && method === 'GET') return route.fulfill({ json: {
    id: 'user-1', organization_id: 'org-1', email: 'driver@example.test', display_name: '王工',
  } })
  if (pathname.endsWith('/users/user-1/permissions') && method === 'GET') {
    return route.fulfill({ json: { permissions: ['document.view', 'document.edit'] } })
  }
  if (pathname === '/api/v2/spaces' && method === 'GET') return route.fulfill({ json: spaces })
  if (pathname === '/api/v2/users/me/preferences/current-space' && method === 'PUT') {
    state.preferenceBodies.push(request.postDataJSON())
    if (state.failNextSwitch) {
      state.failNextSwitch = false
      return route.fulfill({ status: 503, json: { detail: '偏好服务暂不可用' } })
    }
    return route.fulfill({ json: { current_space_id: request.postDataJSON().space_id } })
  }
  if (pathname === '/api/v2/dashboard/summary' && method === 'GET') {
    const spaceId = new URL(request.url()).searchParams.get('space_id')
    state.summarySpaces.push(spaceId)
    return route.fulfill({ json: summaries[spaceId] })
  }
  if (pathname === '/api/v2/tasks' && method === 'GET') {
    return route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 20 } })
  }
  if (pathname === '/api/v2/approvals' && method === 'GET') {
    return route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 20 } })
  }
  return route.fulfill({ status: 501, json: { detail: `未声明 API：${method} ${pathname}` } })
})

try {
  await page.goto(`${base}/app/dashboard`)
  await page.getByText('个人空间线路图', { exact: true }).waitFor({ timeout: 5_000 })
  const switcher = page.getByTestId('space-switcher')
  await switcher.getByText('我的技术资料', { exact: true }).waitFor()
  const projectOption = page.locator('.space-switcher-menu .ant-dropdown-menu-item')
    .filter({ hasText: 'CR450 项目组' }).filter({ visible: true })
  await switcher.click()
  await projectOption.click()
  await page.getByText('空间切换失败', { exact: false }).waitFor({ timeout: 5_000 })
  await page.getByText('个人空间线路图', { exact: true }).waitFor()
  if (!(await switcher.textContent() || '').includes('我的技术资料')) throw new Error('失败后可见空间未回滚')
  if (state.summarySpaces.includes('space-project')) throw new Error('偏好保存失败前请求了新空间工作台')

  await switcher.click()
  await projectOption.click()
  await page.getByText('项目空间联调记录', { exact: true }).waitFor({ timeout: 5_000 })
  if (!(await switcher.textContent() || '').includes('CR450 项目组')) throw new Error('成功后未提交新空间')
  if (state.preferenceBodies.length !== 2
    || state.preferenceBodies.some(body => body.space_id !== 'space-project')) {
    throw new Error(`空间偏好请求体错误：${JSON.stringify(state.preferenceBodies)}`)
  }
  if (state.summarySpaces.join(',') !== 'space-personal,space-project') {
    throw new Error(`工作台请求时序错误：${state.summarySpaces.join(',')}`)
  }
  if (state.problems.length > 0) throw new Error(state.problems.join('\n'))
} finally {
  await browser.close()
}

console.log('[OK] space switching')
