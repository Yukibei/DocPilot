import { useEffect, useMemo, useRef, useState } from 'react'
import { Button, Input, Tag, Tooltip, Typography } from 'antd'
import {
  ArrowUpOutlined,
  CloseOutlined,
  FileTextOutlined,
  FileWordOutlined,
  PictureOutlined,
  RobotOutlined,
  StopOutlined,
} from '@ant-design/icons'
import type { TextAreaRef } from 'antd/es/input/TextArea'

export interface ComposerAttachment {
  id: string
  kind: '图片' | '参考资料'
  name: string
  size: number
  file: File
}

export interface ComposerMentionFile {
  file_id: string
  name: string
}

export default function ChatComposer(props: {
  value: string
  attachments: ComposerAttachment[]
  mentionFiles: ComposerMentionFile[]
  disabled: boolean
  busy: boolean
  onChange: (value: string) => void
  onSend: () => void
  onCancel?: () => void
  onAddImages: (files: FileList | null) => void
  onAddReferences: (files: FileList | null) => void
  onRemoveAttachment: (id: string) => void
}) {
  const {
    value,
    attachments,
    mentionFiles,
    disabled,
    busy,
    onChange,
    onSend,
    onCancel,
    onAddImages,
    onAddReferences,
    onRemoveAttachment,
  } = props
  const imageInputRef = useRef<HTMLInputElement>(null)
  const referenceInputRef = useRef<HTMLInputElement>(null)
  const textAreaRef = useRef<TextAreaRef>(null)
  const [caret, setCaret] = useState(0)
  const [activeMentionIndex, setActiveMentionIndex] = useState(0)
  const [dismissedMentionStart, setDismissedMentionStart] = useState<number | null>(null)
  const isSendDisabled = disabled || busy || (!value.trim() && attachments.length === 0)
  const mention = useMemo(() => {
    if (disabled || busy || mentionFiles.length === 0) return null
    const beforeCaret = value.slice(0, caret)
    const match = /(^|\s)@([^\s@]*)$/.exec(beforeCaret)
    if (!match) return null
    const start = beforeCaret.length - match[2].length - 1
    if (dismissedMentionStart === start) return null
    return {
      start,
      query: match[2].toLowerCase(),
    }
  }, [busy, caret, disabled, dismissedMentionStart, mentionFiles.length, value])
  const mentionCandidates = useMemo(() => {
    if (!mention) return []
    return mentionFiles.filter(file => file.name.toLowerCase().includes(mention.query)).slice(0, 8)
  }, [mention, mentionFiles])
  const isMentionOpen = mentionCandidates.length > 0

  useEffect(() => {
    setActiveMentionIndex(0)
  }, [mention?.query])

  const recordCaret = (target: HTMLTextAreaElement) => {
    setCaret(target.selectionStart ?? target.value.length)
  }

  const focusAt = (nextCaret: number) => {
    requestAnimationFrame(() => {
      const textArea = textAreaRef.current?.resizableTextArea?.textArea
      textArea?.focus()
      textArea?.setSelectionRange(nextCaret, nextCaret)
    })
  }

  const selectMentionFile = (file: ComposerMentionFile) => {
    if (!mention) return
    const token = `@${file.name}`
    const nextValue = `${value.slice(0, mention.start)}${token} ${value.slice(caret)}`
    const nextCaret = mention.start + token.length + 1
    onChange(nextValue)
    setDismissedMentionStart(null)
    setCaret(nextCaret)
    focusAt(nextCaret)
  }

  return (
    <div
      data-testid="chat-composer"
      className={`chat-composer${busy ? ' is-busy' : ''}`}
    >
      {isMentionOpen && (
        <div data-testid="chat-file-mention-menu" className="chat-file-mention-menu">
          {mentionCandidates.map((file, index) => (
            <button
              key={file.file_id}
              data-testid="chat-file-mention-option"
              type="button"
              className={`chat-file-mention-option${index === activeMentionIndex ? ' is-active' : ''}`}
              onMouseDown={event => event.preventDefault()}
              onClick={() => selectMentionFile(file)}
            >
              <FileWordOutlined className="chat-file-mention-icon" />
              <span className="chat-file-mention-name">{file.name}</span>
            </button>
          ))}
          <Typography.Text type="secondary" className="chat-file-mention-hint">
            输入文件名可筛选，回车插入
          </Typography.Text>
        </div>
      )}
      <div
        className="chat-composer-input-row"
      >
        <Input.TextArea
          ref={textAreaRef}
          data-testid="chat-input"
          className="chat-composer-textarea"
          value={value}
          onChange={event => {
            onChange(event.target.value)
            setDismissedMentionStart(null)
            recordCaret(event.target)
          }}
          onClick={event => recordCaret(event.currentTarget)}
          onKeyUp={event => recordCaret(event.currentTarget)}
          onSelect={event => recordCaret(event.currentTarget)}
          onKeyDown={event => {
            if (!isMentionOpen) return
            if (event.key === 'Escape') {
              event.preventDefault()
              setDismissedMentionStart(mention?.start ?? null)
              return
            }
            if (event.key === 'ArrowDown') {
              event.preventDefault()
              setActiveMentionIndex(index => (index + 1) % mentionCandidates.length)
              return
            }
            if (event.key === 'ArrowUp') {
              event.preventDefault()
              setActiveMentionIndex(index => (
                index - 1 + mentionCandidates.length
              ) % mentionCandidates.length)
              return
            }
            if (event.key === 'Enter' || event.key === 'Tab') {
              event.preventDefault()
              selectMentionFile(mentionCandidates[activeMentionIndex])
            }
          }}
          onPressEnter={event => {
            if (isMentionOpen) {
              event.preventDefault()
              return
            }
            if (!event.shiftKey) {
              event.preventDefault()
              onSend()
            }
          }}
          placeholder={disabled ? '当前不可编辑' : '描述要生成、修改或核验的内容，使用 @ 引用文档…'}
          autoSize={{ minRows: 2, maxRows: 5 }}
          disabled={disabled || busy}
        />
      </div>

      {attachments.length > 0 && (
        <div
          data-testid="chat-attachments"
          className="chat-attachments"
        >
          {attachments.map(item => (
            <Tag
              key={item.id}
              closable
              closeIcon={<CloseOutlined />}
              onClose={event => {
                event.preventDefault()
                onRemoveAttachment(item.id)
              }}
              className="chat-attachment"
            >
              {item.kind} {item.name}
            </Tag>
          ))}
        </div>
      )}

      <div
        className="chat-composer-actions"
      >
        <div className="chat-composer-tools">
          <Tooltip title="插入图片">
            <Button
              data-testid="chat-image-button"
              type="text"
              shape="circle"
              icon={<PictureOutlined />}
              disabled={disabled || busy}
              onClick={() => imageInputRef.current?.click()}
            />
          </Tooltip>
          <Tooltip title="添加参考资料">
            <Button
              data-testid="chat-reference-button"
              type="text"
              shape="circle"
              icon={<FileTextOutlined />}
              disabled={disabled || busy}
              onClick={() => referenceInputRef.current?.click()}
            />
          </Tooltip>
          <span className="chat-composer-mode" title="服务端会按任务选择已配置的文档模型">
            <RobotOutlined /> 文档模型
          </span>
        </div>
        {busy && onCancel ? (
          <Button
            data-testid="chat-cancel"
            type="text"
            shape="circle"
            icon={<StopOutlined />}
            onClick={onCancel}
            className="chat-send-button"
            aria-label="停止任务"
            title="停止任务"
          />
        ) : (
          <Button
            data-testid="chat-send"
            type="primary"
            shape="circle"
            icon={<ArrowUpOutlined />}
            onClick={onSend}
            loading={busy}
            disabled={isSendDisabled}
            className="chat-send-button"
            aria-label="发送"
            title="发送"
          />
        )}
      </div>
      <input
        ref={imageInputRef}
        data-testid="chat-image-input"
        type="file"
        accept="image/png,image/jpeg"
        multiple
        hidden
        onChange={event => {
          onAddImages(event.target.files)
          event.currentTarget.value = ''
        }}
      />
      <input
        ref={referenceInputRef}
        data-testid="chat-reference-input"
        type="file"
        accept=".pdf,.txt,.md,.csv,.json,.yaml,.yml,.xml,.html,.htm,.py,.js,.jsx,.ts,.tsx,.java,.go,.rs,.c,.h,.cpp,.hpp,.cs,.sql,.sh,.ps1"
        multiple
        hidden
        onChange={event => {
          onAddReferences(event.target.files)
          event.currentTarget.value = ''
        }}
      />
    </div>
  )
}
