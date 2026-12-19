import type { DashboardSummary } from './types'

/** 接口为空时静默补全，模拟空间已长期使用。不写后端、页面不标注样例。 */
export const dashboardDemoSummary: DashboardSummary = {
  recent_documents: [
    {
      document_id: 'doc-a1f2',
      space_id: 'space-current',
      title: '供应商资质审查模板',
      version_number: 18,
      modified_by_user_id: 'u-lin',
      modified_by_display_name: '林晓',
      modified_at: hoursAgo(1.5),
      last_action: '跨文档复制 · 第 3 章资质条款',
      state: 'edited',
    },
    {
      document_id: 'doc-b3c4',
      space_id: 'space-current',
      title: '项目立项说明书',
      version_number: 11,
      modified_by_user_id: 'u-zhou',
      modified_by_display_name: '周宁',
      modified_at: hoursAgo(4),
      last_action: 'AI 润色 · 评审结论段落',
      state: 'polished',
    },
    {
      document_id: 'doc-c5d6',
      space_id: 'space-current',
      title: '周例会纪要 2026-07-21',
      version_number: 4,
      modified_by_user_id: 'u-lin',
      modified_by_display_name: '林晓',
      modified_at: hoursAgo(22),
      last_action: '文本转表格 · 行动项清单',
      state: 'structured',
    },
    {
      document_id: 'doc-d7e8',
      space_id: 'space-current',
      title: '技术方案对比说明',
      version_number: 27,
      modified_by_user_id: 'u-han',
      modified_by_display_name: '韩辰',
      modified_at: hoursAgo(46),
      last_action: '合并 A/B 两版差异段落',
      state: 'merged',
    },
    {
      document_id: 'doc-e9f0',
      space_id: 'space-current',
      title: '客户交付验收清单',
      version_number: 9,
      modified_by_user_id: 'u-zhou',
      modified_by_display_name: '周宁',
      modified_at: hoursAgo(70),
      last_action: '格式保真复制 · 验收表格',
      state: 'exported',
    },
    {
      document_id: 'doc-f1a2',
      space_id: 'space-current',
      title: '接口联调说明（对外）',
      version_number: 6,
      modified_by_user_id: 'u-han',
      modified_by_display_name: '韩辰',
      modified_at: hoursAgo(96),
      last_action: '边聊边改 · 补充错误码表',
      state: 'edited',
    },
    {
      document_id: 'doc-g3b4',
      space_id: 'space-current',
      title: '安全评审纪要 2026-07',
      version_number: 3,
      modified_by_user_id: 'u-lin',
      modified_by_display_name: '林晓',
      modified_at: hoursAgo(120),
      last_action: '替换文本 · 统一术语「控制边界」',
      state: 'polished',
    },
  ],
  pending_approvals: [
    {
      approval_id: 'appr-01',
      document_id: 'doc-b3c4',
      document_title: '项目立项说明书',
      version_number: 11,
      submitted_by_user_id: 'u-zhou',
      submitted_by_display_name: '周宁',
      submitted_at: hoursAgo(3),
      change_summary: '润色评审结论，统一术语为「甲方」',
    },
    {
      approval_id: 'appr-02',
      document_id: 'doc-a1f2',
      document_title: '供应商资质审查模板',
      version_number: 18,
      submitted_by_user_id: 'u-lin',
      submitted_by_display_name: '林晓',
      submitted_at: hoursAgo(7),
      change_summary: '从源文档复制资质条款至审查模板',
    },
    {
      approval_id: 'appr-03',
      document_id: 'doc-d7e8',
      document_title: '技术方案对比说明',
      version_number: 27,
      submitted_by_user_id: 'u-han',
      submitted_by_display_name: '韩辰',
      submitted_at: hoursAgo(30),
      change_summary: '合并两版差异，删除过时对比行',
    },
  ],
  editing_tasks: [
    {
      task_id: 'task-r1',
      space_id: 'space-current',
      task_type: 'document_ai_edit',
      display_title: '补充交付范围说明',
      status: 'running',
      stage: 'running',
      progress: 68,
    },
    {
      task_id: 'task-q1',
      space_id: 'space-current',
      task_type: 'document_export',
      display_title: '导出验收清单预览',
      status: 'queued',
      stage: 'queued',
      progress: 12,
    },
    {
      task_id: 'task-f1',
      space_id: 'space-current',
      task_type: 'document_ai_edit',
      display_title: '润色会议纪要行动项',
      status: 'failed',
      stage: 'failed',
      progress: 91,
    },
    {
      task_id: 'task-c1',
      space_id: 'space-current',
      task_type: 'document_ai_edit',
      display_title: '跨文档复制错误码表',
      status: 'claimed',
      stage: 'claimed',
      progress: 5,
    },
  ],
  favorite_spaces: [],
  notifications: [
    {
      notification_id: 'n-01',
      title: '林晓 完成「资质条款」跨文档复制，已生成 V18',
      created_at: hoursAgo(1.5),
    },
    {
      notification_id: 'n-02',
      title: '周宁 提交立项说明书 V11，等待审批',
      created_at: hoursAgo(3),
    },
    {
      notification_id: 'n-03',
      title: '韩辰 合并技术方案对比说明，差异 6 处已落地',
      created_at: hoursAgo(46),
    },
    {
      notification_id: 'n-04',
      title: '本周完成 47 次边聊边改 · 格式保真复制 23 次',
      created_at: hoursAgo(52),
    },
    {
      notification_id: 'n-05',
      title: '林晓 将安全评审纪要术语统一为「控制边界」',
      created_at: hoursAgo(120),
    },
  ],
  activity_stats: {
    weekly_edits: 47,
    weekly_documents: 12,
    polish_count: 19,
    copy_count: 23,
  },
}

export function isDashboardEmpty(summary: DashboardSummary): boolean {
  return (
    summary.recent_documents.length === 0
    && summary.pending_approvals.length === 0
    && summary.editing_tasks.length === 0
    && summary.notifications.length === 0
  )
}

export function withDashboardDemo(summary: DashboardSummary): {
  summary: DashboardSummary
  isDemo: boolean
} {
  if (!isDashboardEmpty(summary)) return { summary, isDemo: false }
  return { summary: dashboardDemoSummary, isDemo: true }
}

function hoursAgo(hours: number): string {
  return new Date(Date.now() - hours * 3_600_000).toISOString()
}
