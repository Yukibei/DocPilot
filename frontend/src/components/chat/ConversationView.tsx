import type { RefObject } from 'react'
import { Empty, Space, Spin, Typography } from 'antd'
import { RobotOutlined, UserOutlined } from '@ant-design/icons'
import type { ChatMessage, EditPlan, FileBrief } from '../../types'
import { AiResponse, AiStatusText } from '../ai/AiResponse'
import AiTaskReasoning from '../ai/AiTaskReasoning'
import PlanCard from '../PlanCard'

export interface PlanResult {
  kind: 'executed' | 'need_more' | 'need_chat'
  planId?: string
  plan?: EditPlan
  affected?: { file_id: string; new_version: number }[]
  warnings?: string[]
  text?: string
}

export default function ConversationView(props: {
  sid: string
  messages: ChatMessage[]
  files: FileBrief[]
  fileNames: Record<string, string>
  bottomRef: RefObject<HTMLDivElement | null>
  onPlanResult: (result: PlanResult) => void
  onPlanStatusChange: (planId: string, status: string) => void
}) {
  const { sid, messages, files, fileNames, bottomRef, onPlanResult, onPlanStatusChange } = props
  return (
    <div data-testid="chat-message-area" className="chat-message-area">
      {messages.length === 0 ? (
        <div data-testid="chat-empty-state" className="chat-empty-state">
          <Empty
            style={{ margin: 0 }}
            description={files.length ? (
              <>试试对我说：<br />「把 A 文件第 3 章的表格复制到 B 文件"质量保证"一节后面」<br />「把刚复制过去的内容润色得更正式一些」</>
            ) : (
              <>直接描述要生成的文档，系统会自动新建 Word；也可以先附加 PDF、Markdown、文本或源码作为参考资料。</>
            )}
          />
        </div>
      ) : null}
      {messages.map(item => (
        <article key={item.message_id} className={`chat-message chat-message-${item.role}`}>
          <Space size={6} className="chat-message-author">
            {item.role === 'user' ? <UserOutlined /> : <RobotOutlined />}
            <Typography.Text type="secondary">{item.role === 'user' ? '我' : 'DocPilot'}</Typography.Text>
          </Space>
          <div className="chat-message-bubble">
            {item.role === 'assistant' && item.executionSteps?.length ? (
              <AiTaskReasoning steps={item.executionSteps} active={Boolean(item.streaming)} />
            ) : null}
            <AiResponse text={item.content} streaming={item.streaming} />
            {item.streaming && !item.executionSteps?.length ? (
              <div className="chat-streaming">
                <Spin size="small" />
                <AiStatusText>{item.statusLine || '正在分析任务并建立修改步骤'}</AiStatusText>
              </div>
            ) : null}
          </div>
          {item.plan && item.plan_id ? (
            <div className="chat-plan-card">
              <PlanCard
                sid={sid}
                planId={item.plan_id}
                plan={item.plan}
                status={item.plan_status || 'draft'}
                fileNames={fileNames}
                onResult={onPlanResult}
                onStatusChange={onPlanStatusChange}
              />
            </div>
          ) : null}
        </article>
      ))}
      <div ref={bottomRef} />
    </div>
  )
}
