import {
  ArrowRightOutlined,
  CheckCircleOutlined,
  DiffOutlined,
  FileSearchOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
} from '@ant-design/icons'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import './module-hub.css'

type ModuleName = 'retrieval' | 'generation' | 'validation'

interface ModuleConfig {
  code: string
  title: string
  description: string
  icon: ReactNode
  status: string
  primaryLabel: string
  primaryRoute: string
  available: string[]
  planned: string[]
}

const CONFIG: Record<ModuleName, ModuleConfig> = {
  retrieval: {
    code: '03 / INTELLIGENT RETRIEVAL',
    title: '智能检索模块',
    description: '围绕结构类型、规范编号、条款号和关键词，检索带章节位置与原文证据的知识素材。',
    icon: <SearchOutlined />,
    status: '已有真实检索能力',
    primaryLabel: '进入知识检索',
    primaryRoute: '/app/knowledge',
    available: ['Qdrant 语义召回', 'PostgreSQL 原文回取', '章节路径与段落定位', '复用策略和人工复核标记'],
    planned: ['独立高级检索表单', '规范编号/条款号精确过滤', 'CAD 构件与图纸索引'],
  },
  generation: {
    code: '05 / BID GENERATION',
    title: '生成投标书模块',
    description: '从已确认的招标要求和知识库证据出发，组织章节草稿、引用附录和交付文件。',
    icon: <DiffOutlined />,
    status: '已有受控生成与三文件产物',
    primaryLabel: '进入招标工作区',
    primaryRoute: '/app/tenders/workspace',
    available: ['带证据的章节生成', '未知事实显式占位', '必须条款汇编', '第三章与投标编制稿'],
    planned: ['十一类投标章节模板', '资源曲线和进度计划', '生成前一致性门禁'],
  },
  validation: {
    code: '06 / DOCUMENT VALIDATION',
    title: '文档校验模块',
    description: '统一呈现响应覆盖、规范引用、参数一致性、章节完整性和审核问题。',
    icon: <SafetyCertificateOutlined />,
    status: '已具备引用与要求覆盖核验',
    primaryLabel: '查看编辑与差异',
    primaryRoute: '/editor',
    available: ['引用覆盖率', '无依据断言检测', '数字来源核查', '招标要求覆盖率'],
    planned: ['规范有效性与强条检查', '危大工程专项审核', '图文一致性', 'Word/WPS 批注审核报告'],
  },
}

export function ModuleHubPage({ module }: { module: ModuleName }) {
  const config = CONFIG[module]
  return <main className="module-hub-page page-enter">
    <header className="module-hub-hero">
      <div className="module-hub-icon">{config.icon}</div>
      <div><span>{config.code}</span><h1>{config.title}</h1><p>{config.description}</p></div>
      <Link to={config.primaryRoute}>{config.primaryLabel} <ArrowRightOutlined /></Link>
    </header>
    <div className="module-hub-status"><CheckCircleOutlined /><span><b>{config.status}</b><small>现有能力继续复用，不因模块重组而删除</small></span></div>
    <section className="module-hub-columns">
      <article>
        <header><FileSearchOutlined /><div><span>CURRENT</span><h2>当前可用</h2></div></header>
        <ol>{config.available.map((item, index) => <li key={item}><b>0{index + 1}</b><span>{item}</span></li>)}</ol>
      </article>
      <article className="is-planned">
        <header><DiffOutlined /><div><span>ROADMAP</span><h2>后续开发</h2></div></header>
        <ol>{config.planned.map((item, index) => <li key={item}><b>0{index + 1}</b><span>{item}</span></li>)}</ol>
      </article>
    </section>
  </main>
}

export default ModuleHubPage
