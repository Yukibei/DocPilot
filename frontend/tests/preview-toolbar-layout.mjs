import { mkdir, readFile } from 'node:fs/promises'
import path from 'node:path'
import { chromium } from 'playwright'

const root = process.cwd()
const frontendUrl = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const logsDir = path.join(root, 'logs')
const screenshotPath = path.join(logsDir, 'preview-toolbar-layout.png')
const sampleDocx = path.join(root, 'backend', 'tests', '_target_b.docx')

const files = [
  {
    file_id: 'f1',
    name: '动车组零部件采购（技术部分）.doc',
    current_version: 2,
    versions: [
      { version: 1, note: '初始导入', ts: 1_789_001_432 },
      { version: 2, note: '采购清单更新', ts: 1_789_004_832 },
    ],
  },
]

async function box(locator, name) {
  const value = await locator.boundingBox()
  if (!value) throw new Error(`元素不可见: ${name}`)
  return value
}

function radius(value) {
  return Number.parseFloat(value.replace('px', ''))
}

async function main() {
  await mkdir(logsDir, { recursive: true })
  const docxBuffer = await readFile(sampleDocx)

  const browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({ viewport: { width: 1180, height: 520 } })
  const page = await context.newPage()
  await page.route(`${frontendUrl}/api/v2/auth/me`, route => route.fulfill({ json: {
    id: 'legacy-layout-user', organization_id: 'legacy-layout-org',
    email: 'legacy-layout@example.test', display_name: '旧编辑器布局测试',
  } }))
  await page.route(`${frontendUrl}/api/v2/organizations/legacy-layout-org/users/legacy-layout-user/permissions`, route => {
    return route.fulfill({ json: { permissions: ['document.view', 'document.edit'] } })
  })
  const pageErrors = []
  const failedResponses = []

  page.on('pageerror', error => pageErrors.push(error.message))
  page.on('response', response => {
    if (response.status() >= 500) failedResponses.push(`${response.status()} ${response.url()}`)
  })

  await page.route('**/api/sessions', async route => {
    if (route.request().method() === 'POST') {
      await route.fulfill({ json: { code: 0, data: { session_id: 'mock-session' } } })
      return
    }
    await route.fulfill({
      json: {
        code: 0,
        data: [{
          session_id: 'mock-session',
          updated_at: 1_789_004_900,
          files,
          assets: [],
          message_count: 0,
          plans: {},
        }],
      },
    })
  })
  await page.route('**/api/sessions/mock-session', async route => {
    await route.fulfill({
      json: {
        code: 0,
        data: {
          session_id: 'mock-session',
          updated_at: 1_789_004_900,
          files,
          assets: [],
          message_count: 0,
          plans: {},
        },
      },
    })
  })
  await page.route('**/api/sessions/mock-session/messages', async route => {
    await route.fulfill({ json: { code: 0, data: [] } })
  })
  await page.route('**/api/sessions/mock-session/files', async route => {
    await route.fulfill({ json: { code: 0, data: files } })
  })
  await page.route('**/api/sessions/mock-session/files/f1/structure**', async route => {
    await route.fulfill({ json: { code: 0, data: { outline: [], blocks: [] } } })
  })
  await page.route('**/api/sessions/mock-session/files/f1/content**', async route => {
    await route.fulfill({
      body: docxBuffer,
      headers: {
        'content-type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      },
    })
  })

  try {
    await page.goto(`${frontendUrl}/legacy/editor`, { waitUntil: 'networkidle' })
    await page.getByText('DocPilot', { exact: false }).waitFor()
    await page.getByTestId('file-uploader').setInputFiles({
      name: files[0].name,
      mimeType: 'application/msword',
      buffer: Buffer.from('mock file'),
    })
    await page.getByTestId('preview-toolbar').waitFor()

    const titleBox = await box(page.getByTestId('preview-title-chip'), '文档标题区')
    const selectBox = await box(page.locator('.preview-version-select'), '版本选择')
    const refreshBox = await box(page.getByTestId('preview-refresh'), '刷新按钮')
    const downloadBox = await box(page.getByTestId('preview-download'), '下载按钮')

    const titleStyle = await page.getByTestId('preview-title-chip').evaluate(element => getComputedStyle(element).borderRadius)
    const selectStyle = await page.locator('.preview-version-select').evaluate(
      element => getComputedStyle(element).borderRadius,
    )
    const refreshStyle = await page.getByTestId('preview-refresh').evaluate(element => getComputedStyle(element).borderRadius)
    const downloadStyle = await page.getByTestId('preview-download').evaluate(element => getComputedStyle(element).borderRadius)

    const controls = [titleBox, selectBox, refreshBox, downloadBox]
    for (let index = 1; index < controls.length; index += 1) {
      const previous = controls[index - 1]
      const current = controls[index]
      const sameRow = Math.min(previous.y + previous.height, current.y + current.height)
        - Math.max(previous.y, current.y) > 1
      if (sameRow && current.x - (previous.x + previous.width) < 8) {
        throw new Error(`工具栏同行控件间距不足: ${index - 1} -> ${index}`)
      }
    }
    if ([titleStyle, selectStyle, refreshStyle, downloadStyle].some(value => radius(value) > 6)) {
      throw new Error(`工具栏控件圆角过大，不符合紧凑文档工具风格: ${[titleStyle, selectStyle, refreshStyle, downloadStyle].join(', ')}`)
    }
    if (Math.abs(titleBox.height - refreshBox.height) > 2 || Math.abs(selectBox.height - downloadBox.height) > 2) {
      throw new Error('工具栏控件高度不统一')
    }
    const toolbarBox = await box(page.getByTestId('preview-toolbar'), '预览工具栏')
    for (const [name, control] of [['标题区', titleBox], ['版本选择', selectBox], ['刷新', refreshBox], ['下载', downloadBox]]) {
      if (control.x < toolbarBox.x || control.x + control.width > toolbarBox.x + toolbarBox.width) {
        throw new Error(`${name} 被裁切到预览工具栏之外`)
      }
    }
    if (pageErrors.length > 0) throw new Error(`页面脚本错误: ${pageErrors.join(' | ')}`)
    if (failedResponses.length > 0) throw new Error(`接口 5xx: ${failedResponses.join(' | ')}`)

    await page.getByTestId('preview-toolbar').screenshot({ path: screenshotPath })
    console.log('[OK] 预览工具栏布局验证通过')
    console.log(`screenshot: ${screenshotPath}`)
  } catch (error) {
    await page.screenshot({ path: screenshotPath, fullPage: true }).catch(() => undefined)
    throw error
  } finally {
    await browser.close()
  }
}

main().catch(error => {
  console.error(error)
  console.error(`screenshot target: ${screenshotPath}`)
  process.exit(1)
})
