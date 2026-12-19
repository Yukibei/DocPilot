import { AuditOutlined, DashboardOutlined, EditOutlined, ReadOutlined, SyncOutlined } from '@ant-design/icons'
import { Link, useLocation } from 'react-router-dom'

type NavigationKey = 'dashboard' | 'knowledge' | 'tasks' | 'approvals' | 'editor'

function getActiveNavigation(pathname: string, hash: string): NavigationKey {
  if (pathname === '/editor' || pathname === '/legacy/editor') return 'editor'
  if (pathname.startsWith('/app/knowledge')) return 'knowledge'
  if (pathname === '/app/tasks' || hash === '#editing-tasks') return 'tasks'
  if (pathname === '/app/approvals' || hash === '#pending-approvals') return 'approvals'
  return 'dashboard'
}

export function AppNavigation() {
  const location = useLocation()
  const activeNavigation = getActiveNavigation(location.pathname, location.hash)
  // 顶部导航固定展示全部入口，避免权限接口抖动导致菜单“消失”
  const items = [
    { key: 'dashboard' as const, icon: <DashboardOutlined />, label: '工作台', to: '/app/dashboard' },
    { key: 'knowledge' as const, icon: <ReadOutlined />, label: '知识库', to: '/app/knowledge' },
    { key: 'tasks' as const, icon: <SyncOutlined />, label: '编辑任务', to: '/app/tasks' },
    { key: 'approvals' as const, icon: <AuditOutlined />, label: '审批中心', to: '/app/approvals' },
    { key: 'editor' as const, icon: <EditOutlined />, label: '文档编辑器', to: '/editor' },
  ]

  return <nav data-testid="app-navigation" className="top-navigation" aria-label="主要功能">
    {items.map(item => {
      const active = activeNavigation === item.key
      return <Link
        key={item.key}
        data-testid={`nav-${item.key}`}
        className={`top-nav-link${active ? ' is-active' : ''}`}
        aria-current={active ? 'page' : undefined}
        to={item.to}
      >
        {item.icon}
        <span>{item.label}</span>
      </Link>
    })}
  </nav>
}
