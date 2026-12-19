import { ArrowRightOutlined, CheckCircleOutlined, DownloadOutlined, ExclamationCircleOutlined, ReloadOutlined, SafetyCertificateOutlined } from '@ant-design/icons'
import { Alert, Button, Empty, Select, Tag } from 'antd'
import { Link } from 'react-router-dom'
import { useSpace } from '../spaces/SpaceProvider'
import { tenderWorkspaceApi } from '../tenders/workspace/api'
import { useTenderWorkspace } from '../tenders/workspace/useTenderWorkspace'
import { ModuleProcess, type ModuleProcessStep } from '../workflow/ModuleProcess'
import './validation.css'

type CheckState = 'passed' | 'blocked' | 'review'

interface ValidationCheck {
  key: string
  label: string
  scope: string
  state: CheckState
  summary: string
  action: string
}

const stateLabel: Record<CheckState, string> = { passed: '通过', blocked: '阻断', review: '待人工' }
const stateColor: Record<CheckState, 'green' | 'red' | 'orange'> = { passed: 'green', blocked: 'red', review: 'orange' }

function processSteps(hasProject: boolean, blocked: number, hasReport: boolean): ModuleProcessStep[] {
  return [
    { key: 'select', label: '选择成果', detail: hasProject ? '已载入项目成果' : '选择招标项目', state: hasProject ? 'done' : 'active' },
    { key: 'rules', label: '规则校验', detail: hasProject ? '检查响应、参数与结构' : '等待项目数据', state: hasProject ? 'done' : 'pending' },
    { key: 'fix', label: '问题整改', detail: blocked ? `${blocked} 项阻断问题` : '无自动阻断项', state: blocked ? 'blocked' : hasProject ? 'done' : 'pending' },
    { key: 'report', label: '审核报告', detail: hasReport ? '报告可下载' : '等待 QA 成果', state: hasReport ? 'active' : 'pending' },
  ]
}

export default function ValidationPage() {
  const { currentSpace } = useSpace()
  const workspace = useTenderWorkspace(currentSpace?.id)
  const { currentProject, projects, data, loading, working, error } = workspace
  const critical = data.clauses.items.filter(item => item.risk_level === 'critical' || item.risk_level === 'high')
  const pendingCritical = critical.filter(item => item.review_status === 'pending')
  const unconfirmedFacts = data.facts.filter(item => !item.confirmed || !item.value?.trim())
  const missingChapters = [3, 9].filter(number => !data.chapters.find(item => item.chapter_number === number)?.confirmed)
  const failedQa = data.artifacts.filter(item => item.qa_status === 'failed')
  const qaReport = data.artifacts.find(item => item.artifact_type === 'qa_report')
  const hazardClauses = data.clauses.items.filter(item => /危大|专项施工|危险性较大/.test(`${item.category}${item.text}`))
  const standardClauses = data.clauses.items.filter(item => /规范|标准|规程|GB|JGJ/.test(`${item.category}${item.text}`))
  const analysisDataReady = Boolean(currentProject
    && ['analyzed', 'review_required', 'generating', 'verifying', 'succeeded'].includes(currentProject.status)
    && (data.chapters.length || data.clauses.total || data.facts.length))

  const checks: ValidationCheck[] = [
    { key: 'response', label: '招标响应与废标风险', scope: `${critical.length} 条高风险条款`, state: !analysisDataReady || pendingCritical.length ? 'blocked' : 'passed', summary: !analysisDataReady ? '解析数据尚未完成同步' : pendingCritical.length ? `${pendingCritical.length} 条高风险条款尚未完成复核` : '高风险条款均已确认或排除', action: '招标解析' },
    { key: 'chapter', label: '章节完整性与结构一致性', scope: '第三章、第九章', state: !analysisDataReady || missingChapters.length ? 'blocked' : 'passed', summary: !analysisDataReady ? '解析数据尚未完成同步' : missingChapters.length ? `第 ${missingChapters.join('、')} 章边界尚未确认` : '关键章节边界已确认', action: '招标解析' },
    { key: 'facts', label: '项目参数与资源一致性', scope: `${data.facts.length} 项项目事实`, state: !analysisDataReady || unconfirmedFacts.length ? 'blocked' : 'passed', summary: !analysisDataReady ? '解析数据尚未完成同步' : unconfirmedFacts.length ? `${unconfirmedFacts.length} 项事实缺失或未确认` : '项目事实均已确认并具有值', action: '招标解析' },
    { key: 'standards', label: '规范引用与强制条文', scope: `${standardClauses.length} 条候选`, state: standardClauses.length ? 'review' : 'review', summary: standardClauses.length ? '已定位规范候选，需人工核对版本有效性与条文号' : '当前解析结果未识别到可自动核验的规范引用', action: '人工复核' },
    { key: 'hazard', label: '危大工程专项检查', scope: `${hazardClauses.length} 条候选`, state: hazardClauses.length ? 'review' : 'review', summary: hazardClauses.length ? '已定位危大工程相关条款，需核对专项方案和论证要求' : '当前解析结果未识别危大工程条款，需结合项目范围人工确认', action: '人工复核' },
    { key: 'qa', label: '成果渲染与 QA 状态', scope: `${data.artifacts.length} 份成果`, state: failedQa.length ? 'blocked' : data.artifacts.length ? 'passed' : 'review', summary: failedQa.length ? `${failedQa.length} 份成果 QA 失败` : data.artifacts.length ? '当前成果未发现后端 QA 失败状态' : '尚未生成可校验成果', action: '生成投标书' },
  ]
  const blocked = checks.filter(item => item.state === 'blocked').length
  const review = checks.filter(item => item.state === 'review').length
  const passed = checks.filter(item => item.state === 'passed').length
  const steps = processSteps(Boolean(currentProject), blocked, Boolean(qaReport))
  const reportUrl = qaReport && currentProject && currentSpace
    ? tenderWorkspaceApi.downloadUrl(currentSpace.id, currentProject.id, qaReport.id)
    : null

  return <main className="validation-page page-enter">
    <header className="validation-header">
      <div><span className="module-kicker">DOCUMENT QA / 文档校验</span><h1>文档校验模块</h1><p>自动检查可确定的阻断项，规范、危大工程等专业判断明确转人工复核。</p></div>
      <Link to="/app/generate">返回投标生成 <ArrowRightOutlined /></Link>
    </header>
    <ModuleProcess steps={steps} />
    {error ? <Alert type="error" showIcon message={error} /> : null}
    <section className="validation-toolbar">
      <label htmlFor="validation-project">校验项目</label>
      <Select id="validation-project" value={currentProject?.id} loading={loading} placeholder="选择已解析项目" options={projects.map(project => ({ value: project.id, label: project.title }))} onChange={workspace.selectProject} />
      <Button icon={<ReloadOutlined />} disabled={!currentProject || working} onClick={() => void workspace.refresh()}>重新读取校验数据</Button>
      {reportUrl ? <a href={reportUrl} download><DownloadOutlined /> 下载 QA 报告</a> : null}
    </section>
    {!currentProject && !loading ? <Empty description="当前空间暂无可校验项目" /> : null}
    {currentProject ? <>
      <section className="validation-summary">
        <div><span className="is-passed"><CheckCircleOutlined /></span><b>{passed}</b><small>自动通过</small></div>
        <div><span className="is-blocked"><ExclamationCircleOutlined /></span><b>{blocked}</b><small>阻断问题</small></div>
        <div><span className="is-review"><SafetyCertificateOutlined /></span><b>{review}</b><small>待人工复核</small></div>
        <p>{blocked ? '当前成果不可直接交付，请先处理阻断项。' : review ? '自动阻断项已清除，仍需完成专业人工复核。' : '校验项均已通过，可进入交付审批。'}</p>
      </section>
      <div className="validation-layout">
        <section className="validation-check-panel">
          <header><div><span>校验清单</span><h2>{currentProject.title}</h2></div><Tag color={blocked ? 'red' : review ? 'orange' : 'green'}>{blocked ? '不可交付' : review ? '待复核' : '可交付'}</Tag></header>
          <div className="validation-check-list">{checks.map(check => <article key={check.key} className={`is-${check.state}`}><span>{check.state === 'passed' ? <CheckCircleOutlined /> : <ExclamationCircleOutlined />}</span><div><header><b>{check.label}</b><Tag color={stateColor[check.state]}>{stateLabel[check.state]}</Tag></header><small>{check.scope}</small><p>{check.summary}</p></div><em>{check.action}</em></article>)}</div>
        </section>
        <aside className="validation-action-panel">
          <header><span>整改路线</span><h2>下一步处理</h2></header>
          {blocked ? <Alert type="error" showIcon message={`${blocked} 项问题阻断交付`} description="章节、条款和项目事实必须回到招标解析工作区完成确认。" /> : null}
          <ol>
            <li><b>01</b><div><strong>处理解析阻断项</strong><small>确认章节边界、高风险条款和项目事实</small></div><Link to="/app/tenders/workspace">进入解析</Link></li>
            <li><b>02</b><div><strong>重新生成成果</strong><small>整改后生成新的 Word 版本和 QA 产物</small></div><Link to="/app/generate">进入生成</Link></li>
            <li><b>03</b><div><strong>专业人工复核</strong><small>核对规范有效性、强条、危大工程和图文一致性</small></div><span>线下确认</span></li>
            <li><b>04</b><div><strong>提交审批</strong><small>无阻断项后进入版本审批和交付</small></div><Link to="/app/approvals">审批中心</Link></li>
          </ol>
        </aside>
      </div>
    </> : null}
  </main>
}
