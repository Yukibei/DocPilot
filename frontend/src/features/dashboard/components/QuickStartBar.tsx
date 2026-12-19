import {
  AuditOutlined,
  DatabaseOutlined,
  EditOutlined,
  UnorderedListOutlined,
} from '@ant-design/icons'

interface QuickStartBarProps {
  onOpenKnowledge: () => void
  onOpenEditor: () => void
  onOpenTasks: () => void
  onOpenApprovals: () => void
}

const actions = [
  {
    key: 'editor',
    icon: <EditOutlined />,
    title: '处理文档',
    desc: '上传 PDF / Word，用对话完成解析、入库和生成',
    action: 'editor' as const,
  },
  {
    key: 'knowledge',
    icon: <DatabaseOutlined />,
    title: '知识库',
    desc: '导入历史 Word，检索引用并辅助生成',
    action: 'knowledge' as const,
  },
  {
    key: 'tasks',
    icon: <UnorderedListOutlined />,
    title: '运行任务',
    desc: '查看解析、生成、导出的实时状态',
    action: 'tasks' as const,
  },
  {
    key: 'approvals',
    icon: <AuditOutlined />,
    title: '审批中心',
    desc: '确认生成与修改结果后再交付',
    action: 'approvals' as const,
  },
]

export function QuickStartBar({ onOpenKnowledge, onOpenEditor, onOpenTasks, onOpenApprovals }: QuickStartBarProps) {
  const run = (action: 'knowledge' | 'editor' | 'tasks' | 'approvals') => {
    if (action === 'knowledge') onOpenKnowledge()
    if (action === 'editor') onOpenEditor()
    if (action === 'tasks') onOpenTasks()
    if (action === 'approvals') onOpenApprovals()
  }

  return <section className="dashboard-quickstart" aria-label="快速开始">
    {actions.map(item => (
      <button key={item.key} type="button" className="dashboard-quickstart-card" onClick={() => run(item.action)}>
        <span className="dashboard-quickstart-icon">{item.icon}</span>
        <span>
          <strong>{item.title}</strong>
          <small>{item.desc}</small>
        </span>
      </button>
    ))}
  </section>
}
