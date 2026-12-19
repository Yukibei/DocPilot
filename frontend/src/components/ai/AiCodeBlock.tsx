import { CheckOutlined, CopyOutlined } from '@ant-design/icons'
import { useState } from 'react'
import './ai.css'

export default function AiCodeBlock({ language, code }: { language: string; code: string }) {
  const [copied, setCopied] = useState(false)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1200)
    } catch {
      setCopied(false)
    }
  }

  return (
    <section className="ai-code-block" aria-label={`${language || '文本'}代码块`}>
      <header>
        <code>{language || 'text'}</code>
        <button type="button" onClick={() => void copy()} aria-label="复制代码">
          {copied ? <CheckOutlined /> : <CopyOutlined />}
          {copied ? '已复制' : '复制'}
        </button>
      </header>
      <pre><code>{code}</code></pre>
    </section>
  )
}
