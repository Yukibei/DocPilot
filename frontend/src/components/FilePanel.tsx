import { useState } from 'react'
import { App, Badge, Button, Popconfirm, Tooltip, Typography, Upload } from 'antd'
import { DeleteOutlined, FileWordOutlined, InboxOutlined } from '@ant-design/icons'
import type { AssetBrief, FileBrief } from '../types'
import { api } from '../api/legacy-client'
import DocOutline from './DocOutline'
import VersionTimeline from './VersionTimeline'
import { errorMessage } from '../utils/errors'
import ReferenceList from './files/ReferenceList'
import ResourceToolbar from './files/ResourceToolbar'

export default function FilePanel(props: {
  sid: string
  files: FileBrief[]
  assets: AssetBrief[]
  selectedFid: string | null
  onSelect: (fid: string) => void
  onFilesChanged: () => void
  onPreviewVersion: (version: number) => void
  onRollback: (version: number) => void
  onDelete: (fid: string) => Promise<void>
}) {
  const { message } = App.useApp()
  const {
    sid, files, assets, selectedFid, onSelect, onFilesChanged,
    onPreviewVersion, onRollback, onDelete,
  } = props
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<number | null>(null)

  const selectedFile = files.find(f => f.file_id === selectedFid) || null

  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        height: '100%',
        minHeight: 0,
        background: '#f5f5f7',
        overflowX: 'hidden',
        overflowY: 'hidden',
      }}
    >
      <div
        data-testid="sidebar-upload-section"
        style={{
          flex: '0 0 auto',
          padding: '12px 12px 10px',
          background: '#f5f5f7',
        }}
      >
        <ResourceToolbar sid={sid} onChanged={onFilesChanged} />
        <Upload.Dragger
          data-testid="file-uploader"
          multiple
          accept=".doc,.docx,.pdf"
          showUploadList={false}
          disabled={uploading}
          style={{
            height: 168,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            background: '#fff',
          }}
          customRequest={async ({ file, onSuccess, onError }) => {
            setUploading(true)
            setUploadProgress(0)
            const f = file as File
            const hide = message.loading(
              f.name.toLowerCase().endsWith('.doc')
                ? `正在上传并转换 ${f.name}（.doc 转换约需 10~30 秒）…`
                : `正在上传解析 ${f.name}…`,
              0,
            )
            try {
              if (f.name.toLowerCase().endsWith('.pdf')) {
                await api.uploadReferences(sid, [f], progress => setUploadProgress(progress.percent))
              } else {
                await api.uploadFiles(sid, [f], progress => setUploadProgress(progress.percent))
              }
              onSuccess?.({})
              message.success(`${f.name} 已解析并可供 AI 使用`)
              onFilesChanged()
            } catch (e) {
              const uploadError = e instanceof Error ? e : new Error(errorMessage(e))
              onError?.(uploadError)
              message.error(`${f.name}: ${uploadError.message}`)
            } finally {
              hide()
              setUploading(false)
              setUploadProgress(null)
            }
          }}
        >
          <div className="editor-upload-content">
            <InboxOutlined />
            <span>
              <strong>导入 PDF 或 Word</strong>
              <small>
                {uploadProgress === null
                  ? '上传一次，后续由 AI 调用解析、入库和生成工具'
                  : uploadProgress < 100
                    ? `正在上传 ${uploadProgress}%`
                    : '传输完成，正在解析文档'}
              </small>
            </span>
          </div>
        </Upload.Dragger>
      </div>

      <section
        data-testid="sidebar-files-section"
        style={{
          flex: '0 0 auto',
          padding: '0 8px 12px',
          background: '#fff',
          borderTop: '1px solid #e5e5ea',
          borderBottom: '1px solid #e5e5ea',
        }}
      >
        <Typography.Text type="secondary" style={{ margin: '12px 0 4px', fontSize: 12, display: 'block' }}>
          文件列表（点击切换预览）
        </Typography.Text>
        <div>
          {files.map(f => (
            <div key={f.file_id} style={{ padding: 0, marginBottom: 6 }}>
              <div
                className="editor-file-row"
                role="button"
                tabIndex={0}
                onClick={() => onSelect(f.file_id)}
                onKeyDown={event => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    onSelect(f.file_id)
                  }
                }}
                style={{
                  width: '100%',
                  minWidth: 0,
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: 8,
                  cursor: 'pointer',
                  borderRadius: 10,
                  padding: '8px 8px',
                  border: f.file_id === selectedFid ? '1px solid #99cfff' : '1px solid transparent',
                  background: f.file_id === selectedFid ? '#eaf4ff' : undefined,
                }}
              >
                <FileWordOutlined
                  style={{ flex: '0 0 auto', marginTop: 2, fontSize: 20, color: '#007aff' }}
                />
                <div style={{ minWidth: 0, flex: 1, overflow: 'hidden' }}>
                  <Typography.Text
                    strong
                    ellipsis={{ tooltip: f.name }}
                    style={{
                      display: 'block',
                      maxWidth: '100%',
                      fontSize: 13,
                      lineHeight: '18px',
                    }}
                  >
                    {f.name}
                  </Typography.Text>
                  <div
                    style={{
                      minWidth: 0,
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      columnGap: 6,
                      rowGap: 2,
                      marginTop: 3,
                    }}
                  >
                    <Badge
                      color={f.current_version > 1 ? 'green' : 'blue'}
                      text={
                        <span style={{ fontSize: 12, lineHeight: '18px', whiteSpace: 'nowrap' }}>
                          当前 v{f.current_version}
                        </span>
                      }
                    />
                    <Typography.Text type="secondary" style={{ fontSize: 12, lineHeight: '18px' }}>
                      共 {f.versions.length} 版
                    </Typography.Text>
                  </div>
                </div>
                <Popconfirm
                  title="永久删除这份文档？"
                  description="文档的全部版本和预览缓存都会删除，无法恢复。"
                  okText="删除"
                  cancelText="取消"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => onDelete(f.file_id)}
                >
                  <Tooltip title="删除文档">
                    <Button
                      className="editor-file-delete"
                      type="text"
                      danger
                      size="small"
                      icon={<DeleteOutlined />}
                      aria-label={`删除 ${f.name}`}
                      onClick={event => event.stopPropagation()}
                    />
                  </Tooltip>
                </Popconfirm>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="editor-reference-section" aria-label="参考资料">
        <Typography.Text type="secondary">参考资料</Typography.Text>
        <ReferenceList assets={assets} />
      </section>

      {selectedFid && (
        <div
          className="scrollbar-hidden"
          data-testid="sidebar-detail-scroll"
          style={{
            flex: '1 1 auto',
            minHeight: 0,
            overflowX: 'hidden',
            overflowY: 'auto',
          }}
        >
          <div className="sidebar-detail-content">
            <section
              data-testid="sidebar-structure-section"
              style={{
                flex: '0 0 auto',
                marginTop: 8,
                background: '#fff',
                borderTop: '1px solid #e5e5ea',
                borderBottom: '1px solid #e5e5ea',
              }}
            >
              <DocOutline sid={sid} fileId={selectedFid} />
            </section>
            <section
              data-testid="sidebar-history-section"
              style={{
                minHeight: 190,
                marginTop: 8,
                background: '#fff',
                borderTop: '1px solid #e5e5ea',
              }}
            >
              <VersionTimeline
                sid={sid}
                file={selectedFile}
                onPreviewVersion={onPreviewVersion}
                onRollback={onRollback}
              />
            </section>
          </div>
        </div>
      )}
    </div>
  )
}
