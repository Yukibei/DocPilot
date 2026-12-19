import { useEffect, useRef, useState } from 'react'
import { Alert, App, Button, Empty, Popconfirm, Select, Space, Spin, Tabs, Tag, Typography } from 'antd'
import { DownloadOutlined, FileWordOutlined, ReloadOutlined, RollbackOutlined, SwapOutlined } from '@ant-design/icons'
import type { TabsProps } from 'antd'
import { renderAsync } from 'docx-preview'
import type { FileBrief } from '../types'
import { api } from '../api/legacy-client'
import DiffView from './DiffView'
import { errorMessage } from '../utils/errors'

const MAX_BROWSER_PREVIEW_BYTES = 40 * 1024 * 1024

function formatFileSize(sizeBytes: number): string {
  if (sizeBytes < 1024 * 1024) return `${(sizeBytes / 1024).toFixed(1)} KiB`
  return `${(sizeBytes / 1024 / 1024).toFixed(1)} MiB`
}

export default function PreviewPanel(props: {
  sid: string
  file: FileBrief | null
  refreshKey: number
  onFilesChanged: () => void
  externalVersion?: number
}) {
  const { message } = App.useApp()
  const { sid, file, refreshKey, onFilesChanged, externalVersion } = props
  const [tab, setTab] = useState<'fast' | 'pdf' | 'diff'>('fast')
  const [version, setVersion] = useState<number | undefined>(undefined)
  const [loading, setLoading] = useState(false)
  const [pdfNonce, setPdfNonce] = useState(0)
  const docxHost = useRef<HTMLDivElement>(null)

  const effVersion = externalVersion ?? version ?? file?.current_version
  const diffVersion = effVersion ?? file?.current_version ?? 1
  const isHistory = file && effVersion !== file.current_version

  useEffect(() => {
    setVersion(undefined)
  }, [file?.file_id, file?.current_version, refreshKey])

  // 外部版本切换联动
  useEffect(() => {
    if (externalVersion !== undefined) setVersion(externalVersion)
  }, [externalVersion])

  useEffect(() => {
    if (diffVersion <= 1 && tab === 'diff') {
      setTab('fast')
    }
  }, [diffVersion, tab])

  useEffect(() => {
    if (!file || tab !== 'fast' || !docxHost.current) return
    let cancelled = false
    const host = docxHost.current
    host.innerHTML = ''
    if (file.size_bytes > MAX_BROWSER_PREVIEW_BYTES) {
      setLoading(false)
      return
    }
    setLoading(true)
    ;(async () => {
      try {
        const resp = await fetch(api.contentUrl(sid, file.file_id, 'docx', effVersion))
        if (!resp.ok) throw new Error(`加载失败 HTTP ${resp.status}`)
        const blob = await resp.blob()
        if (cancelled) return
        await renderAsync(blob, host, undefined, {
          className: 'docx-preview', inWrapper: true, ignoreLastRenderedPageBreak: false,
        })
      } catch (e) {
        if (!cancelled) message.error(errorMessage(e, '预览加载失败'))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => { cancelled = true }
  }, [sid, file?.file_id, effVersion, tab, refreshKey])

  useEffect(() => { setPdfNonce(n => n + 1) }, [file?.file_id, effVersion, refreshKey])

  if (!file) {
    return <Empty style={{ marginTop: 120 }} description="上传并选择文件后在此预览" />
  }

  const hasDiff = diffVersion > 1
  const handleTabChange: TabsProps['onChange'] = key => {
    if (key === 'fast' || key === 'pdf' || key === 'diff') {
      setTab(key)
    }
  }

  return (
    <div className="editor-preview-panel">
      <div
        data-testid="preview-toolbar"
        className="preview-toolbar"
      >
        <div className="preview-toolbar-row">
          <div
            data-testid="preview-title-chip"
            className="preview-title-chip"
          >
            <FileWordOutlined className="preview-file-icon" />
            <Typography.Text
              strong
              ellipsis={{ tooltip: file.name }}
              className="preview-file-name"
            >
              {file.name}
            </Typography.Text>
          </div>
          <Select
            className="preview-version-select"
            size="middle"
            value={effVersion}
            onChange={v => setVersion(v)}
            options={[...file.versions].reverse().map(v => ({
              value: v.version,
              label: `v${v.version}${v.version === file.current_version ? '（当前）' : ''} ${v.note.slice(0, 10)}`,
            }))}
          />
          {isHistory && (
            <Popconfirm
              title={`回滚到 v${effVersion}？`}
              description="当前版本指针将指向该历史版本（原版本仍保留可再切回）"
              onConfirm={async () => {
                try {
                  await api.rollback(sid, file.file_id, effVersion!)
                  message.success(`已回滚到 v${effVersion}`)
                  onFilesChanged()
                } catch (e) { message.error(errorMessage(e)) }
              }}
            >
              <Button
                size="middle"
                icon={<RollbackOutlined />}
                danger
                className="preview-rollback-button"
              >
                回滚到此版本
              </Button>
            </Popconfirm>
          )}
          <Button
            data-testid="preview-refresh"
            size="middle"
            icon={<ReloadOutlined />}
            onClick={() => { setPdfNonce(n => n + 1); setVersion(v => v) }}
            className="preview-icon-button"
          />
          <Button
            data-testid="preview-download"
            size="middle" type="primary" icon={<DownloadOutlined />}
            href={api.downloadUrl(sid, file.file_id, effVersion)} target="_blank"
            className="preview-download-button"
          >
            下载
          </Button>
        </div>
      </div>

      <Tabs
        activeKey={tab}
        onChange={handleTabChange}
        size="small"
        className="preview-tabs"
        items={[
          { key: 'fast', label: '快速预览' },
          { key: 'pdf', label: '高保真 PDF' },
          ...(hasDiff ? [{
            key: 'diff',
            label: (
              <Space size={4}>
                <SwapOutlined />
                变更对比
                <Tag color="green" style={{ fontSize: 10, lineHeight: '16px', marginLeft: 2 }}>NEW</Tag>
              </Space>
            ),
          }] : []),
        ]}
      />

      <div className="preview-scroll scrollbar-hidden editor-preview-content">
        {tab === 'fast' && (
          file.size_bytes > MAX_BROWSER_PREVIEW_BYTES ? (
            <Alert
              type="info"
              showIcon
              title="大文档已成功上传"
              description={
                `文件大小 ${formatFileSize(file.size_bytes)}，已保留给 AI 解析、检索和生成任务使用。` +
                '为避免浏览器内存溢出，快速排版预览不加载超过 40 MiB 的 Word 文件。'
              }
              style={{ margin: 24 }}
            />
          ) : (
            <Spin spinning={loading} style={{ minHeight: 200 }}>
              <div ref={docxHost} className="docx-host" />
            </Spin>
          )
        )}
        {tab === 'pdf' && (
          <iframe
            key={pdfNonce}
            title="pdf-preview"
            src={api.contentUrl(sid, file.file_id, 'pdf', effVersion) + `&_=${pdfNonce}`}
            style={{ width: '100%', height: '100%', border: 'none', background: '#fff' }}
          />
        )}
        {tab === 'diff' && hasDiff && (
          <DiffView
            sid={sid}
            fileId={file.file_id}
            oldVersion={diffVersion - 1}
            newVersion={diffVersion}
          />
        )}
      </div>
    </div>
  )
}
