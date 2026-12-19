import { useEffect, useRef, useState } from 'react'
import { App } from 'antd'
import type { ChatMessage, FileBrief } from '../types'
import { api } from '../api/legacy-client'
import { cancelAgentRun, createAgentRun, listAgentRuns } from '../api/run-client'
import ChatComposer from './ChatComposer'
import type { ComposerAttachment } from './ChatComposer'
import { useEditorActivities } from './activity/useEditorActivities'
import ConversationView from './chat/ConversationView'
import type { PlanResult } from './chat/ConversationView'
import { attachmentFiles, formatAttachmentSize } from './chat/attachments'
import { followAgentRun } from './chat/followAgentRun'

let seq = 0
const nid = () => `local_${++seq}`

function errorText(value: unknown): string {
  return value instanceof Error ? value.message : String(value)
}

export default function ChatPanel(props: {
  sid: string
  files: FileBrief[]
  selectedFileId: string | null
  fileNames: Record<string, string>
  hasFiles: boolean
  onExecuted: (affected: { file_id: string; new_version: number }[], warnings: string[]) => void
  onActivity?: () => void
  onResourcesChanged: () => Promise<void> | void
}) {
  const { message } = App.useApp()
  const {
    sid, files, selectedFileId, fileNames, hasFiles,
    onExecuted, onActivity, onResourcesChanged,
  } = props
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [attachments, setAttachments] = useState<ComposerAttachment[]>([])
  const [busy, setBusy] = useState(false)
  const [activeRunId, setActiveRunId] = useState<string | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const runAbortRef = useRef<AbortController | null>(null)
  const { activities, refresh: refreshActivities } =
    useEditorActivities(sid, true)

  useEffect(() => {
    let cancelled = false
    setMessages([])
    setInput('')
    setAttachments([])
    setBusy(false)
    setActiveRunId(null)
    runAbortRef.current?.abort()
    ;(async () => {
      try {
        const [history, runs] = await Promise.all([api.getMessages(sid), listAgentRuns(sid)])
        if (cancelled) return
        const active = runs.find(run => run.status === 'queued' || run.status === 'running')
        if (!active) {
          setMessages(history)
          return
        }
        const assistantId = `run_${active.run_id}`
        setMessages([...history, {
          message_id: assistantId,
          role: 'assistant',
          content: active.assistant_text,
          streaming: true,
          statusLine: active.current_detail,
        }])
        setBusy(true)
        setActiveRunId(active.run_id)
        void followRun(active.run_id, assistantId, active.last_event_seq, active.assistant_text)
      } catch (error) {
        if (!cancelled) message.error(`恢复历史对话失败：${errorText(error)}`)
      }
    })()
    return () => {
      cancelled = true
      runAbortRef.current?.abort()
    }
  }, [sid])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const terminalActivityRef = useRef('')
  useEffect(() => {
    const latest = [...activities].reverse().find(item => (
      item.stage === 'execution_completed' || item.stage === 'execution_failed'
    ))
    if (!latest || latest.activity_id === terminalActivityRef.current) return
    terminalActivityRef.current = latest.activity_id
    void Promise.all([api.getMessages(sid), onResourcesChanged()]).then(([history]) => {
      setMessages(history)
    }).catch(() => undefined)
  }, [activities, onResourcesChanged, sid])

  const patchMsg = (id: string, patch: Partial<ChatMessage>) =>
    setMessages(ms => ms.map(m => (m.message_id === id ? { ...m, ...patch } : m)))

  const appendMsg = (m: ChatMessage) => setMessages(ms => [...ms, m])

  const addImages = (files: FileList | null) => {
    setAttachments(current => [...current, ...attachmentFiles(files, '图片')])
  }

  const addReferences = (files: FileList | null) => {
    setAttachments(current => [...current, ...attachmentFiles(files, '参考资料')])
  }

  const removeAttachment = (id: string) => {
    setAttachments(current => current.filter(item => item.id !== id))
  }

  async function followRun(
    runId: string,
    assistantId: string,
    after: number,
    initialText = '',
  ) {
    runAbortRef.current?.abort()
    const controller = new AbortController()
    runAbortRef.current = controller
    try {
      const history = await followAgentRun({
        sid,
        runId,
        assistantId,
        after,
        initialText,
        signal: controller.signal,
        patchMessage: patchMsg,
        refreshActivities,
      })
      if (!controller.signal.aborted) {
        setMessages(history)
        void refreshActivities()
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        patchMsg(assistantId, { content: errorText(error), streaming: false })
      }
    } finally {
      if (!controller.signal.aborted) {
        setBusy(false)
        setActiveRunId(null)
      }
    }
  }

  const cancelRun = async () => {
    if (!activeRunId) return
    try {
      await cancelAgentRun(sid, activeRunId)
    } catch (error) {
      message.error(`停止失败：${errorText(error)}`)
    }
  }

  const send = async () => {
    const text = input.trim()
    if ((!text && attachments.length === 0) || busy) return
    const pendingAttachments = attachments
    const attachmentText = pendingAttachments.length
      ? `附件：${pendingAttachments.map(item => `${item.kind}《${item.name}》(${formatAttachmentSize(item.size)})`).join('；')}`
      : ''
    const instruction = text || '请读取本轮附件，提炼内容并生成结构完整的 Word 文档。'
    const messageText = [instruction, attachmentText].filter(Boolean).join('\n\n')
    setInput('')
    setAttachments([])
    setBusy(true)
    appendMsg({ message_id: nid(), role: 'user', content: messageText })
    const aid = nid()
    appendMsg({
      message_id: aid,
      role: 'assistant',
      content: '',
      streaming: true,
      statusLine: pendingAttachments.length ? '正在准备附件…' : '正在准备文档任务…',
    })

    let assetIds: string[] = []
    if (!hasFiles) {
      patchMsg(aid, { statusLine: '正在创建用于输出的 Word 文档…' })
      try {
        await api.createBlankDocument(sid)
        await onResourcesChanged()
      } catch (error) {
        setInput(text)
        setAttachments(pendingAttachments)
        setBusy(false)
        patchMsg(aid, {
          content: `无法创建生成文档：${errorText(error)}`,
          streaming: false,
          statusLine: undefined,
        })
        return
      }
    }

    if (pendingAttachments.length > 0) {
      try {
        const imageFiles = pendingAttachments.filter(item => item.kind === '图片').map(item => item.file)
        const referenceFiles = pendingAttachments.filter(item => item.kind === '参考资料').map(item => item.file)
        const [images, references] = await Promise.all([
          imageFiles.length ? api.uploadAssets(sid, imageFiles, progress => {
            patchMsg(aid, { statusLine: progress.percent < 100
              ? `正在上传图片 ${progress.percent}%…`
              : '图片已传输，正在登记资源…' })
          }) : Promise.resolve([]),
          referenceFiles.length ? api.uploadReferences(sid, referenceFiles, progress => {
            patchMsg(aid, { statusLine: progress.percent < 100
              ? `正在上传参考资料 ${progress.percent}%…`
              : '文件已传输，正在解析正文并建立索引…' })
          }) : Promise.resolve([]),
        ])
        assetIds = [...images, ...references].map(item => item.asset_id)
        await onResourcesChanged()
        patchMsg(aid, { statusLine: '参考资料已读取，正在分析你的要求…' })
      } catch (error) {
        setInput(text)
        setAttachments(pendingAttachments)
        setBusy(false)
        patchMsg(aid, {
          content: `附件读取失败：${errorText(error)}`,
          streaming: false,
          statusLine: undefined,
        })
        return
      }
    }

    try {
      const run = await createAgentRun(
        sid,
        messageText,
        assetIds,
        selectedFileId ? [selectedFileId] : [],
      )
      setActiveRunId(run.run_id)
      onActivity?.()
      void refreshActivities()
      void followRun(run.run_id, aid, 0)
    } catch (error) {
      patchMsg(aid, { content: errorText(error), streaming: false, statusLine: undefined })
      setBusy(false)
    }
  }

  const handlePlanResult = (r: PlanResult) => {
    if (r.kind === 'executed') {
      const note = (r.affected || [])
        .map(a => `《${fileNames[a.file_id] || a.file_id}》已生成 v${a.new_version}`)
        .join('；')
      const warn = r.warnings?.length ? `\n注意：${r.warnings.join('；')}` : ''
      appendMsg({ message_id: nid(), role: 'assistant', content: `✅ 修改完成：${note}${warn}\n右侧可预览效果，满意后点击下载；不满意可继续对话调整或回滚版本。` })
      onActivity?.()
      void refreshActivities()
      onExecuted(r.affected || [], r.warnings || [])
    } else if (r.kind === 'need_more' && r.plan && r.planId) {
      appendMsg({
        message_id: nid(), role: 'assistant',
        content: '根据你的补充，我更新了计划，还需确认以下信息：',
        plan_id: r.planId, plan: r.plan, plan_status: 'draft',
      })
    } else if (r.kind === 'need_chat') {
      appendMsg({ message_id: nid(), role: 'assistant', content: r.text || '请补充更多信息。' })
    }
  }

  return (
    <div className="chat-panel">
      <ConversationView
        sid={sid}
        messages={messages}
        files={files}
        fileNames={fileNames}
        bottomRef={bottomRef}
        onPlanResult={handlePlanResult}
        onPlanStatusChange={(pid, status) => setMessages(current => current.map(item => (
          item.plan_id === pid ? { ...item, plan_status: status } : item
        )))}
      />
      <div className="chat-compose-dock">
        <ChatComposer
          value={input}
          attachments={attachments}
          mentionFiles={files}
          disabled={false}
          busy={busy}
          onChange={setInput}
          onSend={send}
          onCancel={activeRunId ? cancelRun : undefined}
          onAddImages={addImages}
          onAddReferences={addReferences}
          onRemoveAttachment={removeAttachment}
        />
      </div>
    </div>
  )
}
