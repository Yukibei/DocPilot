import { mkdir, readFile, stat } from 'node:fs/promises'
import path from 'node:path'
import { chromium } from 'playwright'

const root = process.cwd()
const frontendUrl = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const assetsDir = path.join(root, 'docs', 'assets')
const logsDir = path.join(root, 'logs')
const sourceDoc = path.join(root, '动车组零部件采购（技术部分）.doc')
const targetDoc = path.join(root, 'backend', 'tests', '_target_b.docx')
const planShot = path.join(assetsDir, 'browser-walkthrough-plan.png')
const finalShot = path.join(assetsDir, 'browser-walkthrough-final.png')
const failureShot = path.join(assetsDir, 'browser-walkthrough-failure.png')
const downloadPath = path.join(logsDir, 'browser-walkthrough-result.docx')
const docxContentType = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

async function assertFile(filePath) {
  const info = await stat(filePath)
  if (!info.isFile() || info.size === 0) {
    throw new Error(`测试资产不可用: ${filePath}`)
  }
}

async function waitText(page, text, timeout = 120_000) {
  await page.getByText(text, { exact: false }).first().waitFor({ timeout })
}

function isRecord(value) {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

async function uploadAndIdentify(page, fileInput, filePayload) {
  const responsePromise = page.waitForResponse(response => {
    const url = new URL(response.url())
    return response.request().method() === 'POST' && /\/api\/sessions\/[^/]+\/files$/.test(url.pathname)
  })
  await fileInput.setInputFiles([filePayload])
  const response = await responsePromise
  if (!response.ok()) throw new Error(`上传失败: HTTP ${response.status()} ${response.url()}`)
  const body = await response.json()
  const files = isRecord(body) && Array.isArray(body.data) ? body.data : []
  const uploaded = files.find(file => isRecord(file) && file.name === filePayload.name)
  const match = new URL(response.url()).pathname.match(/\/api\/sessions\/([^/]+)\/files$/)
  if (!isRecord(uploaded) || typeof uploaded.file_id !== 'string' || uploaded.file_id.trim() === '' || !match) {
    throw new Error(`上传响应缺少文件标识: ${filePayload.name}`)
  }
  return { sessionId: match[1], fileId: uploaded.file_id.trim() }
}

function safeError(error) {
  const text = error instanceof Error ? `${error.name}: ${error.message}` : String(error)
  return text.slice(0, 240)
}

function asError(value) {
  return value instanceof Error ? value : new Error(String(value))
}

function assertBrowserHealth(state) {
  const problems = []
  if (state.pageErrors.length > 0) problems.push(`浏览器脚本错误: ${state.pageErrors.join(' | ')}`)
  if (state.requestFailures.length > 0) problems.push(`浏览器请求失败: ${state.requestFailures.join(' | ')}`)
  if (state.consoleProblems.length > 0) problems.push(`浏览器控制台错误或告警: ${state.consoleProblems.join(' | ')}`)
  if (state.failedResponses.length > 0) problems.push(`服务端响应错误: ${state.failedResponses.join(' | ')}`)
  if (problems.length > 0) throw new Error(problems.join('\n'))
}

async function waitUntilReadable(page, readinessRequests, sessionId, fileId, fileName, timeout = 120_000) {
  const deadline = Date.now() + timeout
  let evidence = '尚未请求'
  while (Date.now() < deadline) {
    const contentUrl = `${frontendUrl}/api/sessions/${sessionId}/files/${fileId}/content?format=docx`
    const structureUrl = `${frontendUrl}/api/sessions/${sessionId}/files/${fileId}/structure`
    const requestTimeout = Math.max(1, Math.min(10_000, deadline - Date.now()))
    let content
    let structure
    readinessRequests.add(contentUrl)
    readinessRequests.add(structureUrl)
    try {
      [content, structure] = await Promise.all([
        page.request.get(contentUrl, { timeout: requestTimeout }),
        page.request.get(structureUrl, { timeout: requestTimeout }),
      ])
      const contentType = content.headers()['content-type'] || ''
      const contentBody = content.ok() ? await content.body() : Buffer.alloc(0)
      const hasZipHeader = contentBody.length >= 4
        && contentBody[0] === 0x50 && contentBody[1] === 0x4b
        && contentBody[2] === 0x03 && contentBody[3] === 0x04
      const docxReady = content.ok()
        && contentType.includes(docxContentType)
        && hasZipHeader
      const structureBody = structure.ok() ? await structure.json().catch(() => null) : null
      const data = isRecord(structureBody) ? structureBody.data : null
      const outlineReady = isRecord(data) && Array.isArray(data.outline)
        && data.outline.every(node => isRecord(node) && typeof node.id === 'string'
          && typeof node.title === 'string' && Number.isInteger(node.level))
      const blocksReady = isRecord(data) && Array.isArray(data.blocks) && data.blocks.length > 0
        && data.blocks.every(block => isRecord(block) && typeof block.id === 'string'
          && (block.kind === 'p' || block.kind === 'tbl'))
      const structureReady = isRecord(structureBody) && structureBody.code === 0
        && isRecord(data) && data.file_id === fileId && Number.isInteger(data.block_count)
        && data.block_count > 0 && outlineReady && blocksReady
      evidence = `content=${content.status()}/${contentType || '无类型'}/zip=${hasZipHeader} structure=${structure.status()}/blocks=${blocksReady}`
      if (docxReady && structureReady) return
    } catch (error) {
      evidence = `请求异常: ${safeError(error)}`
    } finally {
      readinessRequests.delete(contentUrl)
      readinessRequests.delete(structureUrl)
      await content?.dispose().catch(() => undefined)
      await structure?.dispose().catch(() => undefined)
    }
    const retryDelay = Math.min(1_000, Math.max(0, deadline - Date.now()))
    if (retryDelay > 0) await new Promise(resolve => setTimeout(resolve, retryDelay))
  }
  throw new Error(`文件转换未就绪: ${fileName} (${fileId})，${evidence}`)
}

async function waitForPlanOrError(page, timeout = 240_000) {
  const plan = page.getByText('修改计划', { exact: false }).first()
  const failure = page.getByText(/⚠️|\[错误\]|模型.*调用失败|HTTP\s*403|INSUFFICIENT_BALANCE|余额不足/i).first()
  const result = await Promise.race([
    plan.waitFor({ timeout }).then(() => ({ kind: 'plan' })),
    failure.waitFor({ timeout }).then(async () => ({ kind: 'error', text: await failure.innerText() })),
  ])
  if (result.kind === 'error') throw new Error(`等待修改计划失败: ${result.text.slice(0, 300)}`)
}

async function main() {
  await mkdir(assetsDir, { recursive: true })
  await mkdir(logsDir, { recursive: true })
  await assertFile(sourceDoc)
  await assertFile(targetDoc)

  let browser
  let page
  const pageErrors = []
  const requestFailures = []
  const consoleProblems = []
  const failedResponses = []
  const readinessRequests = new Set()
  let workflowError
  try {
    browser = await chromium.launch({ headless: true })
    const context = await browser.newContext({
      acceptDownloads: true,
      viewport: { width: 1440, height: 960 },
    })
    page = await context.newPage()
    await page.route(`${frontendUrl}/api/v2/auth/me`, route => route.fulfill({ json: {
      id: 'legacy-walkthrough-user', organization_id: 'legacy-walkthrough-org',
      email: 'legacy-walkthrough@example.test', display_name: '旧编辑器走查',
    } }))
    page.setDefaultTimeout(120_000)

    page.on('pageerror', error => pageErrors.push(error.message))
    page.on('requestfailed', request => {
      if (!readinessRequests.has(request.url())) {
        requestFailures.push(`${request.url()}: ${request.failure()?.errorText}`)
      }
    })
    page.on('console', message => {
      if (message.type() === 'error' || message.type() === 'warning') {
        consoleProblems.push(`${message.type()}: ${message.text()}`)
      }
    })
    page.on('response', response => {
      const status = response.status()
      if (status >= 400 && !readinessRequests.has(response.url())) {
        failedResponses.push(`${status} ${response.url()}`)
      }
    })

  await page.goto(`${frontendUrl}/legacy/editor`, { waitUntil: 'networkidle' })
  await waitText(page, 'DocPilot')

  const fileInput = page.getByTestId('file-uploader')
  const sourcePayload = {
    name: '动车组零部件采购（技术部分）.doc',
    mimeType: 'application/msword',
    buffer: await readFile(sourceDoc),
  }
  const sourceUpload = await uploadAndIdentify(page, fileInput, sourcePayload)
  await waitText(page, '动车组零部件采购', 180_000)
  await waitUntilReadable(page, readinessRequests, sourceUpload.sessionId, sourceUpload.fileId, sourcePayload.name)

  const targetPayload = {
    name: '采购评审报告.docx',
    mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    buffer: await readFile(targetDoc),
  }
  const targetUpload = await uploadAndIdentify(page, fileInput, targetPayload)
  await waitText(page, '采购评审报告.docx', 180_000)
  await page.getByText('采购评审报告.docx', { exact: true }).waitFor({ timeout: 180_000 })
  await waitUntilReadable(page, readinessRequests, targetUpload.sessionId, targetUpload.fileId, targetPayload.name)

  const prompt = [
    '把《动车组零部件采购（技术部分）》里 C1-1 技术规格建议书部分那张产品清单表',
    '（产品名称/产品代号/数量，9 行 3 列）复制到《采购评审报告》的',
    '“供应商提供的产品清单如下”这句话后面。',
    '然后把《采购评审报告》里“综合评审意见”那一段润色得更正式详细一些。',
  ].join('')

  await page.getByTestId('chat-input').fill(prompt)
  await page.getByTestId('chat-send').click()
  await waitForPlanOrError(page)
  await page.screenshot({ path: planShot, fullPage: true })

  await page.getByTestId('plan-confirm').click()
  await waitText(page, '修改完成', 240_000)
  await waitText(page, '变更对比', 120_000)
  await waitText(page, '新增', 120_000)
  await waitText(page, 'v2', 120_000)
  await page.screenshot({ path: finalShot, fullPage: true })

  const downloadPromise = page.waitForEvent('download', { timeout: 60_000 })
  await page.getByRole('link', { name: /下载/ }).last().click()
  const download = await downloadPromise
  await download.saveAs(downloadPath)
  await assertFile(downloadPath)

  } catch (error) {
    workflowError = asError(error)
    if (page) {
      await page.screenshot({ path: failureShot, fullPage: true }).catch(() => undefined)
    }
  } finally {
    let healthError
    if (page) {
      try {
        assertBrowserHealth({ pageErrors, requestFailures, consoleProblems, failedResponses })
      } catch (error) {
        healthError = asError(error)
      }
    }
    if (browser) await browser.close().catch(() => undefined)
    if (workflowError && healthError) {
      throw new AggregateError([workflowError, healthError], '浏览器流程与健康检查均失败')
    }
    if (workflowError) throw workflowError
    if (healthError) throw healthError
  }

  console.log('[OK] 浏览器走查完成')
  console.log(`plan screenshot: ${planShot}`)
  console.log(`final screenshot: ${finalShot}`)
  console.log(`download: ${downloadPath}`)
}

main().catch(async error => {
  console.error(error)
  console.error(`failure screenshot target: ${failureShot}`)
  process.exit(1)
})
