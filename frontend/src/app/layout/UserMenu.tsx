import { LogoutOutlined, UserOutlined } from '@ant-design/icons'
import { Avatar, Button, Dropdown } from 'antd'
import { useAuth } from '../../auth/AuthProvider'

export function UserMenu() {
  const { user, logout } = useAuth()
  return <Dropdown trigger={['click']} menu={{ items: [
    { key: 'identity', disabled: true, label: user?.email ?? '未识别用户' },
    { type: 'divider' },
    { key: 'logout', icon: <LogoutOutlined />, label: '退出登录', onClick: () => void logout() },
  ] }}>
    <Button type="text" className="user-menu-button" aria-label="用户菜单">
      <Avatar size={30} icon={<UserOutlined />} />
      <span><strong>{user?.display_name ?? '企业用户'}</strong><small>技术文档平台</small></span>
    </Button>
  </Dropdown>
}
