import { mkdir, readFile } from 'node:fs/promises'
import path from 'node:path'
import { chromium } from 'playwright'

const root = process.cwd()
const frontendUrl = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const logsDir = path.join(root, 'logs')
const screenshotPath = path.join(logsDir, 'left-panel-layout.png')
const expandedScreenshotPath = path.join(logsDir, 'left-panel-layout-expanded.png')
const sampleDocx = path.join(root, 'backend', 'tests', '_target_b.docx')

const files = [
  {
    file_id: 'f1',
    name: '动车组项目司机室台柜供货技术条件超长文件名用于验证不会覆盖.doc',
    current_version: 2,
    versions: [
      { version: 1, note: '初始导入', ts: 1_789_001_432 },
      { version: 2, note: '更新采购清单和技术条款，验证长备注不会压住时间', ts: 1_789_004_832 },
    ],
    block_count: 36,
    outline_top: ['总体要求', '技术条件'],
  },
  {
    file_id: 'f2',
    name: '采购评审报告-附带一个同样很长的文件名.docx',
    current_version: 1,
    versions: [{ version: 1, note: '初始导入', ts: 1_789_002_132 }],
    block_count: 28,
    outline_top: ['评审意见'],
  },
]

const structure = {
  outline: [
    {
      id: 'p1',
      title: '一、动车组司机室台柜总体供货技术条件和质量要求',
      level: 1,
      children: Array.from({ length: 44 }, (_, index) => ({
        id: `p${index + 2}`,
        title: `1.${index + 1} ${index % 2 === 0 ? '适用范围和交付边界' : '材料、工艺、检验与验收要求'}`,
        level: 2,
      })),
    },
  ],
  blocks: Array.from({ length: 20 }, (_, index) => ({
    id: `tbl_${String(index + 1).padStart(2, '0')}`,
    kind: 'tbl',
    rows: index + 3,
    cols: 4,
  })),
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
  const docxBuffer = await readFile(sampleDocx)

  const browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({ viewport: { width: 482, height: 900 } })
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
    await route.fulfill({ json: { code: 0, data: structure } })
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
    await page.getByText('文档资源', { exact: true }).waitFor()
    await page.getByTestId('file-uploader').setInputFiles({
      name: files[0].name,
      mimeType: 'application/msword',
      buffer: Buffer.from('mock file'),
    })
    await page.getByText('动车组项目司机室台柜供货技术条件', { exact: false }).first().waitFor()
    await page.getByText('文档大纲').first().waitFor()
    await page.getByText('表格清单').first().waitFor()
    await page.getByText('版本历史').first().waitFor()

    const expandedOutline = page.getByText('1.1 适用范围和交付边界').first()
    if (await expandedOutline.isVisible().catch(() => false)) {
      await page.locator('.ant-collapse-header').filter({ hasText: '文档大纲' }).click()
      await expandedOutline.waitFor({ state: 'hidden' })
    }
    await page.locator('.ant-layout-sider').first().screenshot({ path: screenshotPath })

    const fileItemBox = await box(
      page.getByRole('button', {
        name: '动车组项目司机室台柜供货技术条件',
        exact: false,
      }).first(),
      '文件行',
    )
    const outlineBox = await box(page.getByText('文档大纲').first(), '文档大纲')
    const tablesBox = await box(page.getByText('表格清单').first(), '表格清单')
    const versionBox = await box(page.getByText('版本历史').first(), '版本历史')
    const currentTagBox = await box(page.getByText('v2（当前）').first(), '当前版本标签')
    const sidebarBox = await box(page.locator('.ant-layout-sider').first(), '左侧栏')
    const historySectionBox = await box(page.getByTestId('sidebar-history-section'), '历史分区')
    const detailScroll = page.getByTestId('sidebar-detail-scroll')
    const detailSectionBox = await box(detailScroll, '详情滚动分区')

    const pairs = [
      ['文件行', fileItemBox, '文档大纲', outlineBox],
      ['文档大纲', outlineBox, '表格清单', tablesBox],
      ['表格清单', tablesBox, '版本历史', versionBox],
      ['版本历史', versionBox, '当前版本标签', currentTagBox],
    ]
    const collision = pairs.find(([, left, , right]) => overlaps(left, right))
    if (collision) {
      throw new Error(`${collision[0]} 与 ${collision[2]} 发生重叠`)
    }
    const sidebarBottom = sidebarBox.y + sidebarBox.height
    const detailBottom = detailSectionBox.y + detailSectionBox.height
    if (Math.abs(sidebarBottom - detailBottom) > 2) {
      throw new Error('详情滚动区没有填满左侧栏剩余高度')
    }
    if (historySectionBox.height < 190) {
      throw new Error('历史分区高度不足，折叠状态下仍会显得拥挤')
    }

    await page.locator('.ant-collapse-header').filter({ hasText: '文档大纲' }).click()
    await page.getByText('1.44 材料、工艺、检验与验收要求').waitFor()
    const scrollbarState = await detailScroll.evaluate(element => ({
      hiddenClass: element.classList.contains('scrollbar-hidden'),
      scrollbarWidth: window.getComputedStyle(element).scrollbarWidth,
    }))
    if (!scrollbarState.hiddenClass || scrollbarState.scrollbarWidth !== 'none') {
      throw new Error('详情区滚动条隐藏样式未生效')
    }
    await page.waitForFunction(() => {
      const element = document.querySelector('[data-testid="sidebar-detail-scroll"]')
      return element !== null && element.scrollHeight > element.clientHeight
    })
    const scrollState = await detailScroll.evaluate(element => {
      element.scrollTo(0, element.scrollHeight)
      return {
        clientHeight: element.clientHeight,
        scrollHeight: element.scrollHeight,
        scrollTop: element.scrollTop,
      }
    })
    if (scrollState.scrollHeight <= scrollState.clientHeight) {
      throw new Error('大纲展开后详情区没有产生可滚动内容')
    }
    if (scrollState.scrollTop <= 0) {
      throw new Error('大纲展开后详情区无法向下滚动')
    }
    await detailScroll.evaluate(element => {
      element.scrollTo(0, element.scrollHeight)
    })
    const rollbackBox = await box(page.getByText('回滚').first(), '历史底部回滚入口')
    const detailBox = await box(detailScroll, '详情滚动分区')
    if (rollbackBox.y < detailBox.y || rollbackBox.y + rollbackBox.height > detailBox.y + detailBox.height) {
      throw new Error(`大纲展开后无法滚动到版本历史底部: scroll=${JSON.stringify(scrollState)} rollback=${JSON.stringify(rollbackBox)} detail=${JSON.stringify(detailBox)}`)
    }
    await page.mouse.move(250, 840)
    await page.locator('.ant-layout-sider').first().screenshot({ path: expandedScreenshotPath })

    if (pageErrors.length > 0) throw new Error(`页面脚本错误: ${pageErrors.join(' | ')}`)
    if (failedResponses.length > 0) throw new Error(`接口 5xx: ${failedResponses.join(' | ')}`)

    console.log('[OK] 左侧栏布局验证通过')
    console.log(`screenshot: ${screenshotPath}`)
    console.log(`expanded screenshot: ${expandedScreenshotPath}`)
  } catch (error) {
    await page.screenshot({ path: screenshotPath, fullPage: true }).catch(() => undefined)
    throw error
  } finally {
    await browser.close()
  }
}

main().catch(async error => {
  console.error(error)
  console.error(`screenshot target: ${screenshotPath}`)
  process.exit(1)
})
