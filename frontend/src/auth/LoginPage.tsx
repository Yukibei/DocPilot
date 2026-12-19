import { FileWordFilled, LockOutlined, MailOutlined, SafetyCertificateOutlined } from '@ant-design/icons'
import { Alert, Button, Form, Input } from 'antd'
import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/http'
import { useAuth } from './AuthProvider'
import type { LoginInput } from './types'

function loginErrorMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 401) return '邮箱或密码不正确，请重新输入'
  if (error instanceof TypeError) return '无法连接认证服务，请确认后端服务已经启动'
  return error instanceof Error ? error.message : '登录失败，请稍后重试'
}

export default function LoginPage() {
  const { user, login } = useAuth(); const navigate = useNavigate(); const location = useLocation()
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  if (user) return <Navigate to="/app/dashboard" replace />
  const submit = async (input: LoginInput) => {
    setError('')
    setSubmitting(true)
    try {
      await login(input)
      navigate(location.state?.from?.pathname || '/app/dashboard', { replace: true })
    } catch (cause) {
      setError(loginErrorMessage(cause))
    } finally {
      setSubmitting(false)
    }
  }
  return <main className="login-page">
    <div className="login-ambient" aria-hidden="true" />
    <section className="login-intro" aria-label="DocPilot 产品介绍">
      <div className="login-brand"><FileWordFilled /><span>轨文智控</span></div>
      <div className="login-copy">
        <p>边聊边改 · 轻松创作</p>
        <h1>用对话改 Word，<br />像聊天一样写文档。</h1>
        <span>上传文档，用自然语言跨文档复制、润色与编排，预览确认后再落盘下载。</span>
        <ul className="login-tags" aria-label="产品能力">
          <li>边聊边改</li>
          <li>轻松创作</li>
          <li>格式保真</li>
          <li>一键回滚</li>
        </ul>
      </div>
      <div className="login-document-mark" aria-hidden="true">
        <i>DOC</i><b>01</b><em>CREATE</em>
      </div>
    </section>
    <section className="login-panel">
      <div className="login-card">
        <div className="login-card-title">
          <span className="login-icon"><SafetyCertificateOutlined /></span>
          <div><p>企业工作空间</p><h2>登录 DocPilot</h2></div>
        </div>
        {error && <Alert className="login-error" type="error" title={error} showIcon />}
        <Form className="login-form" layout="vertical" requiredMark={false} onFinish={submit}>
          <Form.Item label="企业邮箱" name="username" rules={[{ required: true, message: '请输入企业邮箱' }]}>
            <Input prefix={<MailOutlined />} autoComplete="username" placeholder="name@company.com" />
          </Form.Item>
          <Form.Item label="密码" name="password" rules={[{ required: true, message: '请输入密码' }]}>
            <Input.Password prefix={<LockOutlined />} autoComplete="current-password" placeholder="输入密码" />
          </Form.Item>
          <Button htmlType="submit" type="primary" loading={submitting} block>进入工作台</Button>
        </Form>
        <p className="login-note">仅限已获授权的企业成员访问。登录行为将被记录。</p>
      </div>
    </section>
  </main>
}
