import { useState } from 'react'
import { Button, Dropdown } from 'antd'
import type { MenuProps } from 'antd'
import { DeleteOutlined, DownOutlined } from '@ant-design/icons'
import type { SessionBrief } from '../../types'

function sessionLabel(session: SessionBrief): string {
  const primary = session.files[0]?.name || '空会话'
  const fileCount = session.files.length ? `${session.files.length} 个文件` : '无文件'
  const messageCount = session.message_count ? `${session.message_count} 条消息` : '无消息'
  return `${primary} · ${fileCount} · ${messageCount}`
}

function sessionTime(session: SessionBrief): string {
  if (!session.updated_at) return ''
  return new Date(session.updated_at * 1000).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export default function SessionHistoryDropdown(props: {
  sid: string | null
  sessions: SessionBrief[]
  currentSession: SessionBrief | null
  onSwitch: (sid: string) => void
  onDelete: (sid: string) => Promise<void>
  onRefresh: () => void
}) {
  const { sid, sessions, currentSession, onSwitch, onDelete, onRefresh } = props
  const [open, setOpen] = useState(false)
  const [confirmingDeleteSid, setConfirmingDeleteSid] = useState<string | null>(null)
  const [deletingSid, setDeletingSid] = useState<string | null>(null)

  const handleDelete = async (targetSid: string) => {
    setDeletingSid(targetSid)
    setConfirmingDeleteSid(null)
    try {
      await onDelete(targetSid)
    } finally {
      setDeletingSid(null)
    }
  }

  const menuItems: MenuProps['items'] = sessions.map(session => ({
    key: session.session_id,
    label: (
      <div className="session-menu-item">
        <div className="session-menu-main">
          <span className="session-menu-title">{session.files[0]?.name || '空会话'}</span>
          <span className="session-menu-meta">
            {session.files.length || 0} 个文件 · {session.message_count || 0} 条消息
            {sessionTime(session) ? ` · ${sessionTime(session)}` : ''}
          </span>
        </div>
        {confirmingDeleteSid === session.session_id ? (
          <div className="session-delete-confirm" onClick={event => event.stopPropagation()}>
            <Button
              data-testid={`session-delete-confirm-${session.session_id}`}
              danger
              type="primary"
              size="small"
              loading={deletingSid === session.session_id}
              onClick={event => {
                event.stopPropagation()
                handleDelete(session.session_id)
              }}
            >
              确认
            </Button>
            <Button
              size="small"
              onClick={event => {
                event.stopPropagation()
                setConfirmingDeleteSid(null)
              }}
            >
              取消
            </Button>
          </div>
        ) : (
          <Button
            data-testid={`session-delete-${session.session_id}`}
            type="text"
            danger
            size="small"
            icon={<DeleteOutlined />}
            title="删除会话"
            disabled={deletingSid === session.session_id}
            onClick={event => {
              event.stopPropagation()
              setConfirmingDeleteSid(session.session_id)
            }}
          />
        )}
      </div>
    ),
  }))

  return (
    <Dropdown
      trigger={['click']}
      placement="bottomRight"
      classNames={{ root: 'session-history-dropdown' }}
      open={open}
      menu={{
        items: menuItems,
        selectable: true,
        selectedKeys: sid ? [sid] : [],
        onClick: info => onSwitch(String(info.key)),
      }}
      onOpenChange={nextOpen => {
        setOpen(nextOpen)
        if (!nextOpen) setConfirmingDeleteSid(null)
        if (nextOpen) onRefresh()
      }}
    >
      <Button
        data-testid="session-history"
        size="small"
        className="session-switcher-button"
        title={currentSession ? sessionLabel(currentSession) : '选择会话'}
      >
        <span className="session-switcher-label">
          {currentSession ? sessionLabel(currentSession) : '选择会话'}
        </span>
        <DownOutlined />
      </Button>
    </Dropdown>
  )
}
