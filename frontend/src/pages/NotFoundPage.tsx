import { ArrowLeftOutlined, FileSearchOutlined, FileWordFilled } from '@ant-design/icons'
import { Link } from 'react-router-dom'

export default function NotFoundPage() {
  return <main className="system-page page-enter">
    <header className="system-brand"><FileWordFilled /><strong>轨文智控</strong><span>边聊边改 · 轻松创作</span></header>
    <section className="system-layout"><div className="system-copy">
      <span className="system-code">404</span><p>DOCUMENT ROUTE</p><h1>没有找到这个页面</h1>
      <strong>链接可能已失效，或你访问的地址并不存在。</strong>
      <Link className="system-back-link" to="/app/dashboard"><ArrowLeftOutlined /> 返回工作台</Link>
    </div><div className="system-route-visual" aria-hidden="true">
      <FileSearchOutlined /><span>ROUTE INSPECTION</span><i /><b>未识别文档路径</b><small>请检查地址，或从工作台重新进入</small>
    </div></section>
  </main>
}
