import { access, readFile } from 'node:fs/promises'
import path from 'node:path'
import { chromium } from '@playwright/test'

const cwd = process.cwd()
const root = path.basename(cwd) === 'frontend' ? path.dirname(cwd) : cwd
const base = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const legacyPage = path.join(root, 'frontend', 'src', 'features', 'legacy-editor', 'LegacyEditorPage.tsx')
const routerPath = path.join(root, 'frontend', 'src', 'app', 'router.tsx')
const routeScriptPath = path.join(root, 'scripts', 'frontend', 'legacy-editor-route.sh')
const walkthroughPath = path.join(root, 'frontend', 'tests', 'browser-walkthrough.mjs')

async function verifyIsolationBoundary() {
  await access(legacyPage)
  const [pageSource, routerSource, routeScript, walkthrough] = await Promise.all([
    readFile(legacyPage, 'utf8'),
    readFile(routerPath, 'utf8'),
    readFile(routeScriptPath, 'utf8'),
    readFile(walkthroughPath, 'utf8'),
  ])
  if (!pageSource.includes("../../api/legacy-client")) {
    throw new Error('旧编辑器必须只通过 api/legacy-client 访问旧接口')
  }
  if (!routerSource.includes("../features/legacy-editor/LegacyEditorPage")) {
    throw new Error('旧编辑器路由必须懒加载隔离后的 LegacyEditorPage')
  }
  if (routerSource.includes("import('../App')")) {
    throw new Error('旧编辑器路由仍依赖根 App.tsx')
  }
  if (!routeScript.includes('前端服务未就绪') || !routeScript.includes('if ! check_ready')) {
    throw new Error('旧编辑器路由脚本缺少显式 ready gate')
  }
  const walkthroughMarkers = [
    '0x50', 'content?.dispose()', 'structure?.dispose()', 'Math.min(10_000',
    "message.type() === 'warning'", '等待修改计划失败', 'data.blocks.length > 0',
    "page.on('pageerror'", "page.on('requestfailed'", 'status >= 400',
  ]
  if (walkthroughMarkers.some(marker => !walkthrough.includes(marker))) {
    throw new Error('完整走查缺少 DOCX 就绪、资源释放或错误快速失败保障')
  }
  const walkthroughHealth = walkthrough.lastIndexOf('assertBrowserHealth(')
  const walkthroughClose = walkthrough.lastIndexOf('browser.close(')
  if (walkthroughHealth < 0 || walkthroughClose < walkthroughHealth) {
    throw new Error('完整走查必须在关闭浏览器前完成错误检查')
  }
}

const envelope = data => ({ code: 0, data })
const initialFile = {
  file_id: 'file-1', name: '兼容性验证.docx', current_version: 1,
  versions: [{ version: 1, note: '初始版本', ts: 1 }],
  block_count: 1, outline_top: ['标题'],
}
const session = {
  session_id: 'session-1', updated_at: 1, files: [initialFile], assets: [],
  message_count: 0, plans: { 'plan-1': { status: 'draft', summary: '兼容计划' } },
}

function isRecord(value) {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function asError(value) {
  return value instanceof Error ? value : new Error(String(value))
}

async function waitForCondition(condition, description, timeout = 5_000) {
  const deadline = Date.now() + timeout
  while (!condition()) {
    if (Date.now() >= deadline) throw new Error(`等待超时：${description}`)
    await new Promise(resolve => setTimeout(resolve, 50))
  }
}

function parseJsonBody(request) {
  const raw = request.postData()
  if (raw === null) return { ok: false, detail: '请求体必须是合法 JSON' }
  try {
    return { ok: true, value: JSON.parse(raw) }
  } catch {
    return { ok: false, detail: '请求体 JSON 解析失败' }
  }
}

function assertBrowserHealth(state) {
  const problems = []
  if (state.unknownRequests.length > 0) problems.push(`存在未声明 API：${state.unknownRequests.join(' | ')}`)
  if (state.pageErrors.length > 0) problems.push(`页面运行错误：${state.pageErrors.join(' | ')}`)
  if (state.requestFailures.length > 0) problems.push(`请求失败：${state.requestFailures.join(' | ')}`)
  if (state.consoleProblems.length > 0) problems.push(`控制台错误或告警：${state.consoleProblems.join(' | ')}`)
  if (state.failedResponses.length > 0) problems.push(`非预期 HTTP 错误：${state.failedResponses.join(' | ')}`)
  if (problems.length > 0) throw new Error(problems.join('\n'))
}

async function verifyBrowserCompatibility() {
  let browser
  let page
  const pageErrors = []
  const requestFailures = []
  const consoleProblems = []
  const failedResponses = []
  const pendingApiRequests = new Set()
  let files = [initialFile]
  let chatRequested = false
  let planConfirmed = false
  const unknownRequests = []
  let workflowError
  try {
    const docx = await readFile(path.join(root, 'backend', 'tests', '_target_b.docx'))
    browser = await chromium.launch({ headless: true })
    page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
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
      if (message.type() === 'error' || message.type() === 'warning') {
        consoleProblems.push(`${message.type()}: ${message.text()}`)
      }
    })
    page.on('response', response => {
      if (response.status() >= 400) failedResponses.push(`${response.status()} ${response.url()}`)
    })
    await page.route(`${base}/api/**`, async route => {
      const request = route.request()
      const method = request.method()
      const pathname = new URL(request.url()).pathname
      const failContract = detail => route.fulfill({ status: 400, json: { detail } })
      if (pathname === '/api/v2/auth/me' && method === 'GET') return route.fulfill({ json: {
        id: 'user-1', organization_id: 'org-1', email: 'legacy@example.test', display_name: '旧编辑器用户',
      } })
      if (pathname === '/api/v2/organizations/org-1/users/user-1/permissions' && method === 'GET') {
        return route.fulfill({ json: { permissions: ['document.view', 'document.edit'] } })
      }
      if (pathname === '/api/sessions' && method === 'GET') return route.fulfill({ json: envelope([session]) })
      if (pathname === '/api/sessions/session-1' && method === 'GET') {
        return route.fulfill({ json: envelope({ ...session, files }) })
      }
      if (pathname === '/api/sessions/session-1/messages' && method === 'GET') {
        return route.fulfill({ json: envelope([]) })
      }
      if (pathname === '/api/sessions/session-1/files' && method === 'GET') {
        return route.fulfill({ json: envelope(files) })
      }
      if (pathname === '/api/sessions/session-1/files' && method === 'POST') {
        files = [...files, { ...initialFile, file_id: 'file-2', name: '新上传.docx' }]
        return route.fulfill({ json: envelope(files) })
      }
      const fileRoute = pathname.match(/^\/api\/sessions\/session-1\/files\/([^/]+)\/(structure|content)$/)
      const allowedFile = fileRoute && files.some(file => file.file_id === fileRoute[1])
      if (fileRoute && allowedFile && method === 'GET' && fileRoute[2] === 'structure') {
        return route.fulfill({ json: envelope({ outline: [], blocks: [], tables: [] }) })
      }
      if (fileRoute && allowedFile && method === 'GET' && fileRoute[2] === 'content') {
        return route.fulfill({ status: 200, body: docx, contentType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })
      }
      if (pathname === '/api/sessions/session-1/chat' && method === 'POST') {
        const parsed = parseJsonBody(request)
        if (!parsed.ok) return failContract(parsed.detail)
        const body = parsed.value
        if (!isRecord(body) || body.message !== '验证旧编辑器输入兼容性'
          || !Array.isArray(body.asset_ids) || body.asset_ids.length !== 0) {
          return failContract('chat 请求契约错误')
        }
        chatRequested = true
        const plan = {
          summary: '把兼容性验证文字替换为已验证',
          operations: [{ op: 'replace_text', file_id: 'file-1', find: '兼容性验证', replace: '已验证', max_count: 1 }],
          missing_info: [], risk_notes: '',
        }
        const events = [
          `event: plan\ndata: ${JSON.stringify({ plan_id: 'plan-1', plan, assistant_text: '已生成兼容计划' })}\n\n`,
          'event: done\ndata: {}\n\n',
        ].join('')
        return route.fulfill({ status: 200, contentType: 'text/event-stream', body: events })
      }
      if (pathname === '/api/sessions/session-1/plans/plan-1/confirm' && method === 'POST') {
        const parsed = parseJsonBody(request)
        if (!parsed.ok) return failContract(parsed.detail)
        const body = parsed.value
        const validKeys = isRecord(body) && Object.keys(body).length === 2
          && Object.keys(body).every(key => key === 'answers' || key === 'async_mode')
        const answers = isRecord(body) ? body.answers : null
        if (!validKeys || !isRecord(answers) || Object.keys(answers).length !== 0
          || body.async_mode !== true || 'selected_ops' in body) {
          return failContract('confirm 请求契约错误')
        }
        planConfirmed = true
        return route.fulfill({ json: envelope({
          executed: true, plan_id: 'plan-1', affected_files: [{ file_id: 'file-1', new_version: 2 }], warnings: [],
        }) })
      }
      unknownRequests.push(`${method} ${pathname}`)
      return route.fulfill({ status: 501, json: { detail: `未声明的测试 API: ${method} ${pathname}` } })
    })
    await page.goto(`${base}/legacy/editor`)
    const chatInput = page.getByTestId('chat-input')
    const uploader = page.getByTestId('file-uploader')
    const toolbar = page.getByTestId('preview-toolbar')
    try {
      await Promise.all([
        chatInput.waitFor({ timeout: 5_000 }),
        uploader.waitFor({ state: 'attached', timeout: 5_000 }),
        page.getByTestId('sidebar-upload-section').waitFor({ timeout: 5_000 }),
        toolbar.waitFor({ timeout: 5_000 }),
      ])
    } catch (error) {
      throw new Error(`旧编辑器关键控件不可见；URL=${page.url()}；页面=${await page.locator('body').innerText()}`, { cause: error })
    }

    await chatInput.fill('验证旧编辑器输入兼容性')
    if (await chatInput.inputValue() !== '验证旧编辑器输入兼容性') {
      throw new Error('chat-input 无法交互')
    }
    await uploader.setInputFiles({
      name: '新上传.docx',
      mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      buffer: docx,
    })
    await page.getByText('新上传.docx', { exact: true }).first().waitFor({ timeout: 5_000 })
    await page.getByTestId('preview-refresh').click()
    await page.getByTestId('chat-send').click()
    await page.getByTestId('plan-confirm').waitFor({ timeout: 5_000 })
    await page.getByTestId('plan-confirm').click()
    await page.getByText('修改完成', { exact: false }).waitFor({ timeout: 5_000 })
    await waitForCondition(() => chatRequested && planConfirmed, 'chat SSE 与 confirm 完成')
    await page.screenshot({ path: path.join(root, 'logs', 'editor-1440.png'), fullPage: false })
  } catch (error) {
    workflowError = asError(error)
  } finally {
    let healthError
    if (page) {
      try {
        await waitForCondition(() => pendingApiRequests.size === 0, '全部 API 请求结束')
        assertBrowserHealth({
          unknownRequests, pageErrors, requestFailures, consoleProblems, failedResponses,
        })
      } catch (error) {
        healthError = asError(error)
      }
    }
    await browser?.close()
    if (workflowError && healthError) {
      throw new AggregateError([workflowError, healthError], '旧编辑器流程与浏览器健康检查均失败')
    }
    if (workflowError) throw workflowError
    if (healthError) throw healthError
  }
}

await verifyIsolationBoundary()
await verifyBrowserCompatibility()
console.log('[OK] legacy editor route')
console.log(`screenshot: ${path.join(root, 'logs', 'editor-1440.png')}`)
