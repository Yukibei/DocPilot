import { FileWordFilled } from '@ant-design/icons'
import { Layout } from 'antd'
import { Link } from 'react-router-dom'
import { SpaceSwitcher } from '../../features/spaces/SpaceSwitcher'
import { UserMenu } from './UserMenu'

export function AppHeader() {
  return <Layout.Header data-testid="app-header" className="enterprise-header">
    <Link to="/app/documents" className="product-mark" aria-label="返回文档管理">
      <FileWordFilled />
      <span><strong>轨文智控</strong><small>边聊边改 · 轻松创作</small></span>
    </Link>
    <div className="header-context">
      <span>钢结构 AI 文档工作台</span>
      <small>从资料沉淀到投标交付的一站式流程</small>
    </div>
    <div className="header-actions">
      <SpaceSwitcher />
      <UserMenu />
    </div>
  </Layout.Header>
}
