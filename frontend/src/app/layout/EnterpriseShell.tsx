import { Layout } from 'antd'
import { Outlet } from 'react-router-dom'
import { AppHeader } from './AppHeader'
import { SidebarNavigation } from './SidebarNavigation'

export default function EnterpriseShell() {
  return <Layout className="enterprise-shell">
    <AppHeader />
    <Layout className="enterprise-body">
      <SidebarNavigation />
      <Layout.Content className="enterprise-content"><Outlet /></Layout.Content>
    </Layout>
  </Layout>
}
