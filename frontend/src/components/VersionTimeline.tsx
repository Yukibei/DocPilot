import { Button, Empty, Space, Tag, Typography } from 'antd'
import { ClockCircleOutlined, DownloadOutlined, RollbackOutlined } from '@ant-design/icons'
import type { FileBrief } from '../types'
import { api } from '../api/legacy-client'

function fmtTime(ts: number): string {
  const d = new Date(ts * 1000)
  return `${d.getMonth() + 1}/${d.getDate()} ${d.getHours().toString().padStart(2, '0')}:${d.getMinutes().toString().padStart(2, '0')}:${d.getSeconds().toString().padStart(2, '0')}`
}

export default function VersionTimeline(props: {
  sid: string
  file: FileBrief | null
  onPreviewVersion: (version: number) => void
  onRollback: (version: number) => void
}) {
  const { sid, file, onPreviewVersion, onRollback } = props

  if (!file) return <Empty description="选择文件查看版本" style={{ padding: 20 }} />

  const versions = [...file.versions].reverse()

  return (
    <div style={{ padding: '12px 12px 16px' }}>
      <Typography.Text
        strong
        style={{ display: 'block', marginBottom: 10, fontSize: 12, lineHeight: '18px' }}
      >
        版本历史
      </Typography.Text>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {versions.map((v, index) => {
          const isCurrent = v.version === file.current_version
          const isLast = index === versions.length - 1

          return (
            <div key={v.version} style={{ display: 'flex', gap: 8, minWidth: 0 }}>
              <div
                style={{
                  flex: '0 0 18px',
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                }}
              >
                <ClockCircleOutlined
                  style={{
                    marginTop: 2,
                    fontSize: 14,
                    color: isCurrent ? '#52c41a' : '#bfbfbf',
                  }}
                />
                {!isLast && (
                  <span
                    style={{
                      width: 1,
                      flex: 1,
                      minHeight: 42,
                      marginTop: 4,
                      background: '#f0f0f0',
                    }}
                  />
                )}
              </div>

              <div style={{ minWidth: 0, flex: 1, paddingBottom: 2 }}>
                <div
                  style={{
                    minWidth: 0,
                    display: 'flex',
                    flexWrap: 'wrap',
                    alignItems: 'center',
                    columnGap: 6,
                    rowGap: 2,
                    marginBottom: 3,
                  }}
                >
                  <Tag
                    color={isCurrent ? 'green' : 'default'}
                    style={{ marginInlineEnd: 0, fontSize: 11, lineHeight: '18px' }}
                  >
                    v{v.version}{isCurrent ? '（当前）' : ''}
                  </Tag>
                  <Typography.Text
                    type="secondary"
                    style={{ fontSize: 11, lineHeight: '18px', whiteSpace: 'nowrap' }}
                  >
                    {fmtTime(v.ts)}
                  </Typography.Text>
                </div>

                <Typography.Paragraph
                  ellipsis={{ rows: 2, tooltip: v.note }}
                  style={{ marginBottom: 2, fontSize: 12, lineHeight: '18px', color: '#333' }}
                >
                  {v.note}
                </Typography.Paragraph>

                <Space size={6} wrap>
                  <Button
                    size="small" type="link" style={{ height: 20, fontSize: 11, padding: 0 }}
                    onClick={() => onPreviewVersion(v.version)}
                  >
                    预览
                  </Button>
                  <Button
                    size="small" type="link" style={{ height: 20, fontSize: 11, padding: 0 }}
                    href={api.downloadUrl(sid, file.file_id, v.version)}
                    target="_blank"
                    icon={<DownloadOutlined />}
                  >
                    下载
                  </Button>
                  {!isCurrent && (
                    <Button
                      size="small" type="link" danger style={{ height: 20, fontSize: 11, padding: 0 }}
                      icon={<RollbackOutlined />}
                      onClick={() => onRollback(v.version)}
                    >
                      回滚
                    </Button>
                  )}
                </Space>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
