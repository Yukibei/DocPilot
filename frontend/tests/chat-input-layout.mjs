import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { chromium } from 'playwright'

const root = process.cwd()
const frontendUrl = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const logsDir = path.join(root, 'logs')
const screenshotPath = path.join(logsDir, 'chat-input-layout.png')

const files = [
  {
    file_id: 'f1',
    name: '动车组零部件采购（技术部分）.doc',
    current_version: 1,
    versions: [{ version: 1, note: '初始导入', ts: 1_789_001_432 }],
  },
]
const deletableFiles = [
  {
    file_id: 'f2',
    name: '待删除会话.docx',
    current_version: 1,
    versions: [{ version: 1, note: '初始导入', ts: 1_789_001_400 }],
  },
]

let persistedMessages = []
let deletedStaleSession = false

function sessions() {
  return [
    {
      session_id: 'mock-session',
      updated_at: 1_789_001_500,
      files,
      assets: [],
      message_count: persistedMessages.length,
      plans: {},
    },
    {
      session_id: 'stale-session',
      updated_at: 1_789_001_300,
      files: deletableFiles,
      assets: [],
      message_count: 0,
      plans: {},
    },
  ].filter(session => !deletedStaleSession || session.session_id !== 'stale-session')
}

function overlaps(a, b) {
  return Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x)) > 1
    && Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y)) > 1
}

async function box(locator, name) {
  const value = await locator.boundingBox()
  if (!value) throw new Error(`元素不可见: ${name}`)
  return value
}

async function main() {
  await mkdir(logsDir, { recursive: true })

  const browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({ viewport: { width: 1064, height: 640 } })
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
        data: sessions(),
      },
    })
  })
  await page.route('**/api/sessions/mock-session', async route => {
    await route.fulfill({
      json: {
        code: 0,
        data: {
          session_id: 'mock-session',
          updated_at: 1_789_001_500,
          files,
          assets: [],
          message_count: persistedMessages.length,
          plans: {},
        },
      },
    })
  })
  await page.route('**/api/sessions/stale-session', async route => {
    if (route.request().method() === 'DELETE') {
      deletedStaleSession = true
      await route.fulfill({ json: { code: 0, data: null } })
      return
    }
    await route.fulfill({
      json: {
        code: 0,
        data: {
          session_id: 'stale-session',
          updated_at: 1_789_001_300,
          files: deletableFiles,
          assets: [],
          message_count: 0,
          plans: {},
        },
      },
    })
  })
  await page.route('**/api/sessions/mock-session/messages', async route => {
    await route.fulfill({ json: { code: 0, data: persistedMessages } })
  })
  await page.route('**/api/sessions/mock-session/files', async route => {
    await route.fulfill({ json: { code: 0, data: files } })
  })
  await page.route('**/api/sessions/mock-session/files/f1/structure**', async route => {
    await route.fulfill({ json: { code: 0, data: { outline: [], blocks: [] } } })
  })
  await page.route('**/api/sessions/mock-session/files/f1/content**', async route => {
    await route.fulfill({
      body: Buffer.from(''),
      headers: {
        'content-type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      },
    })
  })
  await page.route('**/api/sessions/mock-session/assets', async route => {
    await route.fulfill({
      json: {
        code: 0,
        data: [{
          asset_id: 'a_mock_image',
          kind: 'image',
          name: '示例图片.png',
          content_type: 'image/png',
          size: 5,
        }],
      },
    })
  })
  await page.route('**/api/sessions/mock-session/chat', async route => {
    const body = JSON.parse(route.request().postData() || '{}')
    if (!Array.isArray(body.asset_ids) || body.asset_ids[0] !== 'a_mock_image') {
      throw new Error('聊天请求没有携带图片 asset_id')
    }
    persistedMessages = [
      { message_id: 'm_user', role: 'user', content: body.message, ts: 1_789_001_600 },
      {
        message_id: 'm_assistant',
        role: 'assistant',
        content: '收到，我会根据你的说明处理附件和修改需求。',
        ts: 1_789_001_601,
      },
    ]
    await route.fulfill({
      body: [
        'event: token',
        'data: {"text":"收到，我会根据你的说明处理附件和修改需求。"}',
        '',
        'event: done',
        'data: {}',
        '',
      ].join('\n'),
      headers: {
        'content-type': 'text/event-stream; charset=utf-8',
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
    await page.getByTestId('session-history').click()
    await page.getByTestId('session-delete-stale-session').click()
    await page.getByTestId('session-delete-confirm-stale-session').click()
    await page.getByTestId('session-delete-stale-session').waitFor({ state: 'detached' })
    if (!deletedStaleSession) {
      throw new Error('历史会话删除没有请求后端 DELETE 接口')
    }
    if (await page.getByText('待删除会话.docx').count()) {
      throw new Error('历史会话删除后仍然显示在下拉列表中')
    }
    await page.keyboard.press('Escape')
    await page.getByTestId('chat-input').waitFor()
    await page.getByTestId('chat-input').fill('@')
    await page.getByTestId('chat-file-mention-menu').waitFor()
    await page.getByTestId('chat-file-mention-option').first().click()
    const mentionedValue = await page.getByTestId('chat-input').inputValue()
    if (!mentionedValue.includes(`@${files[0].name}`)) {
      throw new Error('聊天输入框 @ 文件选择没有插入完整文件名')
    }
    await page.getByTestId('chat-input').fill('把 A 文件的表格复制到 B 文件对应章节后。')
    await page.getByTestId('chat-image-input').setInputFiles({
      name: '示例图片.png',
      mimeType: 'image/png',
      buffer: Buffer.from('image'),
    })
    await page.getByText('图片 示例图片.png').waitFor()

    const messageAreaBox = await box(page.getByTestId('chat-message-area'), '聊天消息区')
    const emptyBox = await box(page.getByTestId('chat-empty-state'), '聊天空状态')
    const composerBox = await box(page.getByTestId('chat-composer'), '聊天输入面板')
    const inputBox = await box(page.getByTestId('chat-input'), '聊天输入框')
    const sendBox = await box(page.getByTestId('chat-send'), '发送按钮')
    const messageAreaCenterY = messageAreaBox.y + messageAreaBox.height / 2
    const emptyCenterY = emptyBox.y + emptyBox.height / 2
    const composerRadius = await page.getByTestId('chat-composer').evaluate(
      element => Number.parseFloat(getComputedStyle(element).borderRadius),
    )
    const composerShadow = await page.getByTestId('chat-composer').evaluate(
      element => getComputedStyle(element).boxShadow,
    )
    const inputLeftInset = inputBox.x - composerBox.x

    if (Math.abs(messageAreaCenterY - emptyCenterY) > 24) {
      throw new Error('聊天空状态没有位于消息区中部')
    }
    if (composerRadius > 6) {
      throw new Error('聊天输入面板圆角过大，不符合紧凑文档工具风格')
    }
    if (composerShadow === 'none') {
      throw new Error('聊天输入面板聚焦时缺少可见焦点提示')
    }
    if (await page.getByTestId('chat-input-accent').count()) {
      throw new Error('聊天输入区不应保留左侧竖线')
    }
    if (inputLeftInset > 30) {
      throw new Error(`聊天输入框左侧留白过大: ${inputLeftInset}`)
    }
    if (await page.getByTestId('chat-file-button').count()) {
      throw new Error('聊天工具栏不应保留未实现的文件附件按钮')
    }
    if (composerBox.height < 94 || composerBox.height > 132) {
      throw new Error(`聊天输入面板高度不符合紧凑工具区: ${composerBox.height}`)
    }
    if (overlaps(inputBox, sendBox)) {
      throw new Error('发送按钮与聊天输入框发生重叠')
    }
    if (sendBox.width < 64) {
      throw new Error('发送按钮宽度不足，无法保持独立操作区')
    }
    await page.getByTestId('chat-send').click()
    await page.getByText('收到，我会根据你的说明处理附件和修改需求。').waitFor()
    await page.reload({ waitUntil: 'networkidle' })
    await page.getByText('收到，我会根据你的说明处理附件和修改需求。').waitFor()
    await page.getByText('附件：图片《示例图片.png》').waitFor()
    if (pageErrors.length > 0) throw new Error(`页面脚本错误: ${pageErrors.join(' | ')}`)
    if (failedResponses.length > 0) throw new Error(`接口 5xx: ${failedResponses.join(' | ')}`)

    await page.screenshot({ path: screenshotPath, fullPage: false })
    console.log('[OK] 聊天输入区布局验证通过')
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
