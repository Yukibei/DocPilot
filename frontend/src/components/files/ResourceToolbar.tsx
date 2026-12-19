import { useState } from 'react'
import { App, Button, Space, Upload } from 'antd'
import { FileAddOutlined, PaperClipOutlined } from '@ant-design/icons'
import { api } from '../../api/legacy-client'
import { errorMessage } from '../../utils/errors'

const REFERENCE_ACCEPT = [
  '.pdf', '.txt', '.md', '.csv', '.json', '.yaml', '.yml', '.xml', '.html',
  '.py', '.js', '.jsx', '.ts', '.tsx', '.java', '.go', '.rs', '.c', '.cpp',
  '.cs', '.sql', '.sh', '.ps1',
].join(',')

export default function ResourceToolbar(props: {
  sid: string
  onChanged: () => Promise<void> | void
}) {
  const { sid, onChanged } = props
  const { message } = App.useApp()
  const [creating, setCreating] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadLabel, setUploadLabel] = useState('添加资料')

  const createBlank = async () => {
    setCreating(true)
    try {
      const file = await api.createBlankDocument(sid, '未命名文档.docx')
      await onChanged()
      message.success(`${file.name} 已创建`)
    } catch (error) {
      message.error(`新建失败：${errorMessage(error)}`)
    } finally {
      setCreating(false)
    }
  }

  return (
    <Space.Compact block className="editor-resource-toolbar">
      <Button icon={<FileAddOutlined />} loading={creating} onClick={createBlank}>
        新建 Word
      </Button>
      <Upload
        multiple
        accept={REFERENCE_ACCEPT}
        showUploadList={false}
        disabled={uploading}
        customRequest={async ({ file, onSuccess, onError }) => {
          setUploading(true)
          setUploadLabel('准备上传')
          try {
            await api.uploadReferences(sid, [file as File], progress => {
              setUploadLabel(progress.percent < 100 ? `上传 ${progress.percent}%` : '正在解析')
            })
            await onChanged()
            onSuccess?.({})
            message.success(`${(file as File).name} 已作为参考资料读取`)
          } catch (error) {
            const uploadError = error instanceof Error ? error : new Error(errorMessage(error))
            onError?.(uploadError)
            message.error(uploadError.message)
          } finally {
            setUploading(false)
            setUploadLabel('添加资料')
          }
        }}
      >
        <Button icon={<PaperClipOutlined />} loading={uploading}>{uploadLabel}</Button>
      </Upload>
    </Space.Compact>
  )
}
