import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Alert, App, Layout, Typography, Spin, Button, Space, Tooltip } from 'antd'
import { FileWordFilled, PlusOutlined, ReadOutlined } from '@ant-design/icons'
import type { AssetBrief, FileBrief, SessionBrief } from '../../types'
import { api } from '../../api/legacy-client'
import FilePanel from '../../components/FilePanel'
import ChatPanel from '../../components/ChatPanel'
import PreviewPanel from '../../components/PreviewPanel'
import SessionHistoryDropdown from '../../components/session/SessionHistoryDropdown'
import { errorMessage } from '../../utils/errors'
import './editor.css'

const CURRENT_SESSION_KEY = 'docpilot.currentSessionId'

export default function LegacyEditorPage() {
  const { message } = App.useApp()
  const [sid, setSid] = useState<string | null>(null)
  const [sessions, setSessions] = useState<SessionBrief[]>([])
  const [files, setFiles] = useState<FileBrief[]>([])
  const [assets, setAssets] = useState<AssetBrief[]>([])
  const [selectedFid, setSelectedFid] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [previewVersion, setPreviewVersion] = useState<number | undefined>(undefined)
  const [bootError, setBootError] = useState<string | null>(null)

  const refreshSessions = async (): Promise<SessionBrief[]> => {
    const list = await api.listSessions()
    setSessions(list)
    return list
  }

  const loadSession = async (nextSid: string) => {
    try {
      const session = await api.getSession(nextSid)
      setBootError(null)
      setSid(nextSid)
      setFiles(session.files)
      setAssets(session.assets)
      setSelectedFid(session.files[0]?.file_id || null)
      setPreviewVersion(undefined)
      setRefreshKey(k => k + 1)
      localStorage.setItem(CURRENT_SESSION_KEY, nextSid)
    } catch (e) {
      localStorage.removeItem(CURRENT_SESSION_KEY)
      throw e
    }
  }

  const createNewSession = async () => {
    try {
      const nextSid = await api.createSession()
      await loadSession(nextSid)
      await refreshSessions()
    } catch (e) {
      const msg = `创建会话失败：${errorMessage(e)}（请确认后端已启动）`
      setBootError(msg)
      message.error(msg)
    }
  }

  const restoreSession = async (cancelled?: () => boolean) => {
      try {
        const list = await refreshSessions()
        if (cancelled?.()) return
        const savedSid = localStorage.getItem(CURRENT_SESSION_KEY)
        const target = savedSid && list.some(s => s.session_id === savedSid)
          ? savedSid
          : list[0]?.session_id
        if (target) {
          await loadSession(target)
        } else {
          await createNewSession()
        }
      } catch (e) {
        if (cancelled?.()) return
        const msg = `恢复会话失败：${errorMessage(e)}（请确认后端已启动）`
        setBootError(msg)
        message.error(msg)
      }
  }

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      await restoreSession(() => cancelled)
    })()
    return () => { cancelled = true }
  }, [])

  const refreshFiles = async () => {
    if (!sid) return
    try {
      const session = await api.getSession(sid)
      setFiles(session.files)
      setAssets(session.assets)
      setSelectedFid(current => (
        current && session.files.some(file => file.file_id === current)
          ? current
          : session.files[0]?.file_id || null
      ))
      await refreshSessions()
    } catch (e) {
      message.error(errorMessage(e))
    }
  }

  const fileNames = useMemo(
    () => Object.fromEntries(files.map(f => [f.file_id, f.name])),
    [files],
  )

  const currentSession = sessions.find(session => session.session_id === sid) || null
  const selectedFile = files.find(f => f.file_id === selectedFid) || null

  const switchSession = (nextSid: string) => {
    if (nextSid === sid) return
    loadSession(nextSid).catch(e => message.error(errorMessage(e)))
  }

  const deleteSession = async (targetSid: string) => {
    const previousSessions = sessions
    setSessions(current => current.filter(session => session.session_id !== targetSid))
    try {
      await api.deleteSession(targetSid)
      message.success('会话已删除')
      const nextSessions = await refreshSessions()
      if (targetSid !== sid) return
      localStorage.removeItem(CURRENT_SESSION_KEY)
      const nextSid = nextSessions[0]?.session_id
      if (nextSid) {
        await loadSession(nextSid)
      } else {
        await createNewSession()
      }
    } catch (e) {
      setSessions(previousSessions)
      message.error(`删除会话失败：${errorMessage(e)}`)
    }
  }

  const handleExecuted = async (affected: { file_id: string; new_version: number }[]) => {
    await refreshFiles()
    if (affected.length) setSelectedFid(affected[0].file_id)
    setPreviewVersion(undefined)
    setRefreshKey(k => k + 1)
  }

  const handleRollback = async (version: number) => {
    if (!sid || !selectedFid) return
    try {
      await api.rollback(sid, selectedFid, version)
      message.success(`已回滚到 v${version}`)
      await refreshFiles()
      setPreviewVersion(undefined)
      setRefreshKey(k => k + 1)
    } catch (e) {
      message.error(errorMessage(e))
    }
  }

  const handleDeleteFile = async (fileId: string) => {
    if (!sid) return
    try {
      await api.deleteFile(sid, fileId)
      await refreshFiles()
      setPreviewVersion(undefined)
      setRefreshKey(key => key + 1)
      message.success('文档已永久删除')
    } catch (error) {
      message.error(`删除文档失败：${errorMessage(error)}`)
    }
  }

  const refreshSessionHistory = () => {
    refreshSessions().catch(e => message.error(errorMessage(e)))
  }

  if (!sid) {
    return (
      <div className="editor-boot-state">
        <Link to="/app/dashboard" className="editor-boot-back">← 返回工作台</Link>
        {bootError ? (
          <Alert
            type="error"
            showIcon
            title="应用启动失败"
            description={bootError}
            action={
              <Space>
                <Button size="small" onClick={() => restoreSession()}>重试</Button>
                <Button size="small" type="primary" onClick={createNewSession}>新建会话</Button>
              </Space>
            }
          />
        ) : (
          <Spin size="large" />
        )}
      </div>
    )
  }

  return (
    <Layout className="editor-shell">
      <Layout.Header className="editor-titlebar">
        <Link to="/app/dashboard" className="editor-product-mark" aria-label="返回工作台" title="返回工作台">
          <FileWordFilled />
          <Typography.Text strong>轨文智控 · 文档编辑器</Typography.Text>
        </Link>
        <SessionHistoryDropdown
          sid={sid}
          sessions={sessions}
          currentSession={currentSession}
          onSwitch={switchSession}
          onDelete={deleteSession}
          onRefresh={refreshSessionHistory}
        />
        <Tooltip title="查看知识源、切片、标签和引用证据">
          <Button className="editor-titlebar-action" type="text" icon={<ReadOutlined />} href="/app/knowledge">
            知识库
          </Button>
        </Tooltip>
        <Button size="small" ghost icon={<PlusOutlined />} onClick={createNewSession}>新会话</Button>
      </Layout.Header>
      <Layout className="editor-workbench">
        <Layout.Sider className="editor-file-pane" width={280} theme="light">
          <div className="editor-pane-label"><span>文档资源</span><small>FILES</small></div>
          <FilePanel
            sid={sid} files={files} assets={assets} selectedFid={selectedFid}
            onSelect={fid => { setSelectedFid(fid); setPreviewVersion(undefined) }}
            onFilesChanged={refreshFiles}
            onPreviewVersion={v => setPreviewVersion(v)}
            onRollback={handleRollback}
            onDelete={handleDeleteFile}
          />
        </Layout.Sider>
        <Layout.Content className="editor-chat-pane">
          <div className="editor-pane-label"><span>智能协作</span><small>ASSISTANT</small></div>
          <ChatPanel
            sid={sid} files={files} selectedFileId={selectedFid}
            fileNames={fileNames} hasFiles={files.length > 0}
            onExecuted={handleExecuted}
            onActivity={refreshSessionHistory}
            onResourcesChanged={refreshFiles}
          />
        </Layout.Content>
        <Layout.Sider className="editor-preview-pane" width="42%" theme="light">
          <PreviewPanel
            sid={sid} file={selectedFile} refreshKey={refreshKey}
            onFilesChanged={refreshFiles}
            externalVersion={previewVersion}
          />
        </Layout.Sider>
      </Layout>
    </Layout>
  )
}
