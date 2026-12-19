import { chromium } from '@playwright/test'

const base = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined,
})
const page = await browser.newPage()
const consoleProblems = []
const pageErrors = []
const requestFailures = []
const failedResponses = []
const pendingApiRequests = new Set()
let permissionFailureConsoleBudget = 0
let completedLogout204 = false
async function waitForCondition(condition, description, timeout = 5_000) {
  const deadline = Date.now() + timeout
  while (!condition()) {
    if (Date.now() >= deadline) throw new Error(`等待超时：${description}`)
    await new Promise(resolve => setTimeout(resolve, 50))
  }
}
async function assertLoginLayout() {
  const layout = await page.evaluate(() => {
    const intro = document.querySelector('.login-intro')
    const card = document.querySelector('.login-card')
    if (!(intro instanceof HTMLElement) || !(card instanceof HTMLElement)) {
      throw new Error('登录页关键区域未渲染')
    }
    return {
      viewportWidth: window.innerWidth,
      viewportHeight: window.innerHeight,
      documentHeight: document.documentElement.scrollHeight,
      introWidth: intro.getBoundingClientRect().width,
      introBackground: getComputedStyle(intro).backgroundColor,
      cardWidth: card.getBoundingClientRect().width,
    }
  })
  if (layout.documentHeight > layout.viewportHeight) {
    throw new Error(`登录页出现纵向滚动：${layout.documentHeight}px > ${layout.viewportHeight}px`)
  }
  if (layout.introWidth < layout.viewportWidth * 0.43) {
    throw new Error(`登录页左侧介绍区过窄：${layout.introWidth}px`)
  }
  if (layout.cardWidth < 460) {
    throw new Error(`登录卡片过窄：${layout.cardWidth}px`)
  }
  if (layout.introBackground !== 'rgb(7, 93, 204)') {
    throw new Error(`登录页未使用蓝色主视觉：${layout.introBackground}`)
  }
}
page.on('pageerror', error => pageErrors.push(error.message))
page.on('request', request => {
  if (new URL(request.url()).pathname.startsWith('/api/')) pendingApiRequests.add(request)
})
page.on('requestfinished', request => pendingApiRequests.delete(request))
page.on('requestfailed', request => {
  pendingApiRequests.delete(request)
  requestFailures.push(`${request.url()}: ${request.failure()?.errorText}`)
})
page.on('console', message => {
  const text = message.text()
  const isProblem = message.type() === 'error' || message.type() === 'warning'
  const isExpectedUnauthorized = text.includes('status of 401 (Unauthorized)')
  const isExpectedPermissionFailure = permissionFailureConsoleBudget > 0
    && text.includes('status of 503 (Service Unavailable)')
  if (isExpectedPermissionFailure) permissionFailureConsoleBudget -= 1
  if (isProblem && !isExpectedUnauthorized && !isExpectedPermissionFailure) {
    consoleProblems.push(text)
  }
})
page.on('response', response => {
  const pathname = new URL(response.url()).pathname
  if (response.status() === 204 && pathname === '/api/v2/auth/logout') completedLogout204 = true
  const expectedUnauthorized = response.status() === 401 && pathname.startsWith('/api/v2/auth/')
  const expectedPermissionFailure = response.status() === 503
    && pathname === '/api/v2/organizations/o1/users/u1/permissions'
  if (response.status() >= 400 && !expectedUnauthorized && !expectedPermissionFailure) {
    failedResponses.push(`${response.status()} ${response.url()}`)
  }
})
let authenticated = false
let permissionFailuresRemaining = 1
await page.route(`${base}/api/**`, async route => {
  const request = route.request()
  const pathname = new URL(request.url()).pathname
  const method = request.method()
  if (pathname === '/api/v2/auth/me' && method === 'GET') return route.fulfill({ status: authenticated ? 200 : 401, json: authenticated ? {
    id: 'u1', organization_id: 'o1', email: 'admin@example.test', display_name: '管理员',
  } : { detail: '未登录' } })
  if (pathname === '/api/v2/auth/login' && method === 'POST') {
    const body = request.postDataJSON()
    if (body.password !== 'correct-password') return route.fulfill({ status: 401, json: { detail: '错误' } })
    authenticated = true
    return route.fulfill({ status: 200, json: { id: 'u1', organization_id: 'o1', email: body.username, display_name: '管理员' } })
  }
  if (pathname === '/api/v2/auth/logout' && method === 'POST') {
    authenticated = false
    return route.fulfill({ status: 204 })
  }
  if (pathname === '/api/v2/organizations/o1/users/u1/permissions' && method === 'GET') {
    if (permissionFailuresRemaining > 0) {
      permissionFailuresRemaining -= 1
      permissionFailureConsoleBudget += 1
      return route.fulfill({ status: 503, json: { detail: '权限服务暂不可用' } })
    }
    return route.fulfill({ json: { permissions: ['document.view', 'approval.review'] } })
  }
  if (pathname === '/api/v2/spaces' && method === 'GET') return route.fulfill({ json: [
    { id: 'space-1', name: '认证测试空间', kind: 'personal', role: 'manager' },
  ] })
  if (pathname === '/api/v2/dashboard/summary' && method === 'GET') return route.fulfill({ json: {
    recent_documents: [], pending_approvals: [], editing_tasks: [], favorite_spaces: [], notifications: [],
  } })
  return route.fulfill({ status: 501, json: { detail: `未声明 API：${method} ${pathname}` } })
})
await page.goto(`${base}/app/dashboard`)
await page.waitForURL('**/login')
await page.getByText('登录 DocPilot', { exact: true }).waitFor()
await assertLoginLayout()
await page.screenshot({ path: '../logs/auth-login.png', fullPage: false })
await page.setViewportSize({ width: 768, height: 720 })
await assertLoginLayout()
await page.screenshot({ path: '../logs/auth-login-narrow.png', fullPage: false })
await page.setViewportSize({ width: 1280, height: 720 })
await page.getByLabel('邮箱').fill('admin@example.test')
await page.getByLabel('密码').fill('wrong')
await page.locator('button[type="submit"]').click()
await page.getByText('邮箱或密码不正确，请重新输入').waitFor()
await page.getByLabel('密码').fill('correct-password')
await page.locator('button[type="submit"]').click()
await page.waitForURL('**/app/dashboard')
await page.getByRole('button', { name: '用户菜单' }).waitFor()
await page.waitForTimeout(300)
await page.screenshot({ path: '../logs/auth-dashboard.png', fullPage: false })
if (await page.getByTestId('nav-approvals').count() !== 0) {
  throw new Error('权限加载失败时不得显示审批导航')
}
await page.getByText('暂无最近文档', { exact: true }).waitFor()
await waitForCondition(() => pendingApiRequests.size === 0, '首次工作台请求结束')
await page.reload()
await page.getByText('企业工作台').waitFor()
await page.getByTestId('nav-approvals').waitFor()
await page.getByText('暂无最近文档', { exact: true }).waitFor()
await waitForCondition(() => pendingApiRequests.size === 0, '刷新后的工作台请求结束')
await page.getByRole('button', { name: '用户菜单' }).click()
const logoutResponse = page.waitForResponse(response => {
  return new URL(response.url()).pathname === '/api/v2/auth/logout' && response.status() === 204
})
await page.getByText('退出登录', { exact: true }).click()
await logoutResponse
await page.waitForURL('**/login')
await waitForCondition(() => pendingApiRequests.size === 0, '退出请求结束')
const unexpectedRequestFailures = requestFailures.filter(value => {
  const expectedLogoutAbort = completedLogout204
    && value.startsWith(`${base}/api/v2/auth/logout: net::ERR_ABORTED`)
  return !expectedLogoutAbort
})
const problems = [
  ...pageErrors.map(value => `页面错误：${value}`),
  ...unexpectedRequestFailures.map(value => `请求失败：${value}`),
  ...consoleProblems.map(value => `控制台错误或告警：${value}`),
  ...failedResponses.map(value => `非预期 HTTP：${value}`),
]
if (problems.length > 0) {
  throw new Error(problems.join('\n'))
}
await browser.close()
console.log('[OK] auth shell')
console.log('screenshots: ../logs/auth-login.png, ../logs/auth-login-narrow.png, ../logs/auth-dashboard.png')
