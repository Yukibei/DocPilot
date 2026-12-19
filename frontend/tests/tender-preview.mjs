import { chromium } from '@playwright/test'

const base = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const taskId = '550e8400-e29b-41d4-a716-446655440000'
let pollCount = 0

const processing = {
  id: taskId,
  title: '招标文件智能处理预览',
  source_filename: '招标文件正文.pdf',
  source_size_bytes: 12_345_678,
  status: 'processing',
  progress: 42,
  stage: '归并必须条款与风险证据',
  elapsed_seconds: 84,
  total_duration_seconds: 360,
  next_release_seconds: 36,
  created_at: '2026-08-03T08:00:00Z',
  documents: [],
}
const completed = {
  ...processing,
  status: 'succeeded',
  progress: 100,
  stage: '三个 Word 已就绪',
  elapsed_seconds: 360,
  next_release_seconds: null,
  documents: [
    ['mandatory_clauses', '01_必须条款及废标风险汇编.docx'],
    ['evaluation_chapter', '02_第三章评标办法.docx'],
    ['bid_draft', '03_投标文件编制稿.docx'],
  ].map(([kind, filename]) => ({
    kind,
    filename,
    download_url: `/api/v2/spaces/space-1/tenders/preview/${taskId}/documents/${kind}`,
  })),
}

const browser = await chromium.launch({ headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } })
  const problems = []
  page.on('pageerror', error => problems.push(`pageerror: ${error.message}`))
  page.on('requestfailed', request => problems.push(`requestfailed: ${request.url()}`))
  page.on('console', message => {
    if (message.type() === 'error' || message.type() === 'warning') {
      problems.push(`console ${message.type()}: ${message.text()}`)
    }
  })
  await page.route(`${base}/api/**`, async route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.pathname === '/api/v2/auth/me') return route.fulfill({ json: {
      id: 'user-1', organization_id: 'org-1', email: 'preview@example.test', display_name: '招标专员',
    } })
    if (url.pathname.endsWith('/users/user-1/permissions')) return route.fulfill({ json: {
      permissions: ['document.view', 'document.download', 'document.edit', 'document.ai_edit'],
    } })
    if (url.pathname === '/api/v2/spaces') return route.fulfill({ json: [
      { id: 'space-1', name: '招标文件项目组', kind: 'project', role: 'manager' },
    ] })
    if (url.pathname.endsWith('/tenders/preview') && request.method() === 'POST') {
      return route.fulfill({ status: 202, json: processing })
    }
    if (url.pathname.endsWith(`/tenders/preview/${taskId}`)) {
      pollCount += 1
      return route.fulfill({ json: pollCount >= 2 ? completed : { ...processing, progress: 73, stage: '提取第三章评标办法' } })
    }
    return route.fulfill({ status: 501, json: { detail: `未声明 API：${request.method()} ${url.pathname}` } })
  })

  await page.goto(`${base}/app/tenders`)
  await page.getByTestId('tender-preview-page').waitFor({ timeout: 5_000 })
  if (await page.getByTestId('nav-tenders').getAttribute('aria-current') !== 'page') {
    throw new Error('招标处理导航未显示选中态')
  }
  await page.locator('input[type="file"]').setInputFiles({
    name: '招标文件正文.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.7\npreview'),
  })
  await page.getByRole('button', { name: '提交智能处理请求' }).click()
  await page.getByText('归并必须条款与风险证据', { exact: true }).first().waitFor()
  await page.getByText('三个 Word 已就绪', { exact: true }).first().waitFor({ timeout: 5_000 })
  for (const filename of completed.documents.map(item => item.filename)) {
    await page.getByText(filename, { exact: true }).waitFor()
  }
  if (await page.getByRole('link', { name: /下载/ }).count() !== 3) {
    throw new Error('三份 Word 下载入口未全部呈现')
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
  if (overflow) throw new Error('1366×768 存在横向溢出')
  await page.waitForTimeout(900)
  await page.evaluate(() => {
    const content = document.querySelector('.enterprise-content')
    if (content instanceof HTMLElement) content.scrollTop = 0
  })
  await page.screenshot({ path: '../logs/tender-preview.png', fullPage: true })
  if (problems.length) throw new Error(problems.join('\n'))
} finally {
  await browser.close()
}

console.log('[OK] tender preview')
