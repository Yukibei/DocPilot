import { App, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { AuthProvider } from '../auth/AuthProvider'
import { enterpriseTheme } from '../theme/antdTheme'

export function AppProviders({ children }: { children: React.ReactNode }) {
  return <ConfigProvider locale={zhCN} theme={enterpriseTheme}>
    <App>
      <AuthProvider>{children}</AuthProvider>
    </App>
  </ConfigProvider>
}
