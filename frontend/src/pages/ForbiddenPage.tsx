import { ArrowLeftOutlined, FileWordFilled, SafetyCertificateOutlined } from '@ant-design/icons'
import { Link } from 'react-router-dom'

export default function ForbiddenPage() {
  return <main className="system-page page-enter">
    <header className="system-brand"><FileWordFilled /><strong>轨文智控</strong><span>边聊边改 · 轻松创作</span></header>
    <section className="system-layout"><div className="system-copy">
      <span className="system-code">403</span><p>ACCESS RESTRICTED</p><h1>此空间暂未向你开放</h1>
      <strong>请联系空间管理员申请所需权限，或返回工作台切换其他空间。</strong>
      <Link className="system-back-link" to="/app/dashboard"><ArrowLeftOutlined /> 返回工作台</Link>
    </div><div className="system-route-visual" aria-hidden="true">
      <SafetyCertificateOutlined /><span>SPACE PERMISSION</span><i /><b>访问边界已生效</b><small>当前身份未获得该空间的查看权限</small>
    </div></section>
  </main>
}
