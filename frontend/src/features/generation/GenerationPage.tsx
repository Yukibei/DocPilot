import {
  ArrowRightOutlined, CheckCircleOutlined, DownloadOutlined,
  ExclamationCircleOutlined, FileWordOutlined, PlayCircleOutlined,
} from '@ant-design/icons'
import { Alert, Button, Empty, Select, Spin, Tag } from 'antd'
import { Link } from 'react-router-dom'
import { useSpace } from '../spaces/SpaceProvider'
import { tenderWorkspaceApi } from '../tenders/workspace/api'
import { useTenderWorkspace } from '../tenders/workspace/useTenderWorkspace'
import type { TenderArtifact, TenderProjectStatus } from '../tenders/workspace/types'
import { ModuleProcess, type ModuleProcessStep } from '../workflow/ModuleProcess'
import './generation.css'

const artifactLabel: Record<TenderArtifact['artifact_type'], string> = {
  must_clauses_docx: '招标文件结构化解析报告', chapter_three_docx: '第三章评标办法',
  bid_draft_docx: '投标文件编制稿', rendered_pdf: '渲染校验稿', qa_report: '质量检查报告',
}
const qaLabel: Record<TenderArtifact['qa_status'], string> = { pending: '待检查', passed: '已通过', failed: '未通过' }
const projectStatusLabel: Record<TenderProjectStatus, string> = {
  uploaded: '已上传', queued: '排队中', extracting: '解析中', analyzed: '已分析',
  review_required: '待复核', generating: '生成中', verifying: '质检中',
  succeeded: '已完成', failed: '失败', cancelled: '已取消',
}

function processSteps(hasProject: boolean, blockers: number, generated: boolean): ModuleProcessStep[] {
  return [
    { key: 'project', label: '选择项目', detail: hasProject ? '已载入招标项目' : '先选择已解析项目', state: hasProject ? 'done' : 'active' },
    { key: 'gate', label: '生成门禁', detail: blockers ? `${blockers} 项信息待确认` : '章节、条款和事实已确认', state: blockers ? 'blocked' : hasProject ? 'done' : 'pending' },
    { key: 'generate', label: '生成投标书', detail: generated ? '生成任务已提交' : '按确认内容组装 Word', state: generated ? 'done' : blockers ? 'pending' : 'active' },
    { key: 'download', label: '下载成果', detail: generated ? '进入成果与校验' : '等待生成完成', state: generated ? 'active' : 'pending' },
  ]
}

export default function GenerationPage() {
  const { currentSpace } = useSpace()
  const workspace = useTenderWorkspace(currentSpace?.id)
  const { currentProject, projects, data, loading, working, error } = workspace
  const reviewClauses = data.clauses.items.filter(item => item.category === 'scoring_condition' || item.risk_level === 'critical' || item.risk_level === 'high')
  const analysisDataReady = Boolean(currentProject
    && ['analyzed', 'review_required', 'generating', 'verifying', 'succeeded'].includes(currentProject.status)
    && (data.chapters.length || data.clauses.total || data.facts.length))
  const clausesReady = reviewClauses.every(item => item.review_status !== 'pending')
  const factsReady = data.facts.every(item => item.confirmed && Boolean(item.value?.trim()))
  const blockers = analysisDataReady
    ? (clausesReady ? 0 : 1) + (factsReady ? 0 : 1)
    : 1
  const generated = data.artifacts.some(item => item.artifact_type === 'must_clauses_docx')

  const gateRows = [
    {
      key: 'clauses', ready: clausesReady, label: '评分项与高风险条款',
      detail: clausesReady ? `${reviewClauses.length} 条评分/风险条款已完成复核` : `${reviewClauses.filter(item => item.review_status === 'pending').length} 条评分/风险条款待复核`,
    }, {
      key: 'facts', ready: factsReady, label: '项目事实与资源承诺',
      detail: factsReady ? `${data.facts.length} 项事实已确认` : `${data.facts.filter(item => !item.confirmed || !item.value?.trim()).length} 项事实待补充`,
    },
  ]

  return <main className="generation-page page-enter">
    <header className="generation-header">
      <div><span className="module-kicker">BID ASSEMBLY / 生成投标书</span><h1>生成投标书模块</h1><p>只使用已确认的招标事实、条款和章节边界生成可追溯成果。</p></div>
      <Link to="/app/tenders/workspace">返回招标解析 <ArrowRightOutlined /></Link>
    </header>
    <ModuleProcess steps={processSteps(Boolean(currentProject), blockers, generated)} />
    {error ? <Alert type="error" showIcon message={error} /> : null}
    <section className="generation-toolbar">
      <label htmlFor="generation-project">当前招标项目</label>
      <Select id="generation-project" value={currentProject?.id} loading={loading} placeholder="选择已上传项目"
        options={projects.map(project => ({ value: project.id, label: `${project.title} · ${projectStatusLabel[project.status]}` }))}
        onChange={workspace.selectProject} />
      <Button type="primary" icon={<PlayCircleOutlined />} disabled={!currentProject || blockers > 0 || working} onClick={() => void workspace.generate()}>
        {working || currentProject?.status === 'generating' ? '生成任务处理中…' : generated ? '再次生成投标书' : '开始生成投标书'}
      </Button>
      <Link to="/app/validation">生成后进入文档校验 <ArrowRightOutlined /></Link>
    </section>
    {!currentProject && !loading ? <Empty description="当前空间暂无已解析项目，请先进入招标解析上传 PDF、Word 或图片" /> : null}
    {currentProject ? <div className="generation-layout">
      <section className="generation-gate-panel">
        <header><div><span>生成前门禁</span><h2>{currentProject.title}</h2></div><Tag color={blockers ? 'red' : 'green'}>{blockers ? `${blockers} 项阻断` : '可以生成'}</Tag></header>
        <p className="generation-project-meta">{currentProject.original_filename} · {currentProject.page_count ? `${currentProject.page_count} 页` : '页数识别中'} · 当前状态：{projectStatusLabel[currentProject.status]}</p>
        <div className="generation-checks">{gateRows.map(row => {
          const ready = analysisDataReady && row.ready
          return <article key={row.key} className={ready ? 'is-ready' : 'is-blocked'}>
            <span>{ready ? <CheckCircleOutlined /> : <ExclamationCircleOutlined />}</span>
            <div><b>{row.label}</b><small>{analysisDataReady ? row.detail : '等待解析结果同步'}</small></div>
            <Link to="/app/tenders/workspace">处理</Link>
          </article>
        })}</div>
        {blockers ? <Alert type="warning" showIcon message="生成按钮已锁定" description="必须先在招标解析工作区完成阻断项复核，避免把未知事实写入正式投标书。" /> : <Alert type="success" showIcon message="生成门禁已通过" description="生成过程会保留条款来源、项目事实和章节结构，完成后可进入文档校验。" />}
      </section>
      <section className="generation-artifacts-panel">
        <header><div><span>成果文件</span><h2>已生成产物</h2></div><small>{data.artifacts.length} 份</small></header>
        {data.artifacts.length ? <div className="generation-artifact-list">{data.artifacts.map(artifact => <article key={artifact.id}>
          <FileWordOutlined /><div><b>{artifact.filename || artifactLabel[artifact.artifact_type]}</b><small>{artifactLabel[artifact.artifact_type]} · V{artifact.version_number} · QA {qaLabel[artifact.qa_status]}</small></div>
          <a href={currentSpace ? tenderWorkspaceApi.downloadUrl(currentSpace.id, currentProject.id, artifact.id) : '#'} download><DownloadOutlined /> 下载</a>
        </article>)}</div> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="完成生成后显示 Word 成果" />}
      </section>
    </div> : null}
    {working ? <div className="generation-working"><Spin /> 正在刷新项目、复核结果和成果状态…</div> : null}
  </main>
}
