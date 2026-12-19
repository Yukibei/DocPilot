import {
  AuditOutlined,
  CheckCircleOutlined,
  DatabaseOutlined,
  DiffOutlined,
  EditOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
  SettingOutlined,
  SyncOutlined,
} from '@ant-design/icons'
import type { ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'

type ModuleKey = 'documents' | 'knowledge' | 'retrieval' | 'tender-analysis' | 'generation' | 'validation'

interface NavItem {
  key: ModuleKey
  label: string
  hint: string
  icon: ReactNode
  to: string
}

const MODULES: NavItem[] = [
  { key: 'documents', label: '文档管理', hint: '导入与归档', icon: <FileTextOutlined />, to: '/app/documents' },
  { key: 'knowledge', label: '知识库', hint: '资料沉淀', icon: <DatabaseOutlined />, to: '/app/knowledge' },
  { key: 'retrieval', label: '智能检索', hint: '证据问答', icon: <SearchOutlined />, to: '/app/retrieval' },
  { key: 'tender-analysis', label: '招标书解析', hint: '条款与风险', icon: <FileSearchOutlined />, to: '/app/tenders/workspace' },
  { key: 'generation', label: '生成投标书', hint: '章节与成果', icon: <DiffOutlined />, to: '/app/generate' },
  { key: 'validation', label: '文档校验', hint: '一致性审查', icon: <SafetyCertificateOutlined />, to: '/app/validation' },
]

function activeKey(pathname: string): ModuleKey {
  if (pathname.startsWith('/app/documents')) return 'documents'
  if (pathname.startsWith('/app/knowledge')) return 'knowledge'
  if (pathname.startsWith('/app/retrieval')) return 'retrieval'
  if (pathname.startsWith('/app/tenders')) return 'tender-analysis'
  if (pathname.startsWith('/app/generate')) return 'generation'
  if (pathname.startsWith('/app/validation')) return 'validation'
  return 'documents'
}

export function SidebarNavigation() {
  const location = useLocation()
  const selected = activeKey(location.pathname)
  return <aside className="sidebar-navigation" data-testid="sidebar-navigation">
    <div className="sidebar-section-label">业务模块</div>
    <nav aria-label="业务模块导航">
      {MODULES.map(item => <Link
        key={item.key}
        to={item.to}
        className={`sidebar-nav-item${selected === item.key ? ' is-active' : ''}`}
        aria-current={selected === item.key ? 'page' : undefined}
      >
        <span className="sidebar-nav-icon">{item.icon}</span>
        <span className="sidebar-nav-copy"><b>{item.label}</b><small>{item.hint}</small></span>
        {selected === item.key ? <CheckCircleOutlined className="sidebar-nav-check" /> : null}
      </Link>)}
    </nav>
    <div className="sidebar-divider" />
    <div className="sidebar-section-label">协同与工具</div>
    <nav aria-label="协同与工具导航">
      <Link to="/editor" className="sidebar-utility-item"><EditOutlined /><span>文档编辑器</span></Link>
      <Link to="/app/tasks" className="sidebar-utility-item"><SyncOutlined /><span>编辑任务</span></Link>
      <Link to="/app/approvals" className="sidebar-utility-item"><AuditOutlined /><span>审批中心</span></Link>
    </nav>
    <div className="sidebar-footer">
      <SettingOutlined />
      <span><b>企业工作区</b><small>模块权限与空间设置</small></span>
    </div>
  </aside>
}

export { MODULES }
