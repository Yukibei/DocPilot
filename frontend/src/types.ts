/** 与后端对应的类型定义 */

export interface FileBrief {
  file_id: string
  name: string
  size_bytes: number
  current_version: number
  versions: { version: number; note: string; ts: number }[]
  block_count?: number
  outline_top?: string[]
}

export interface AssetBrief {
  asset_id: string
  kind: 'image' | 'reference'
  name: string
  content_type: string
  size: number
  text_chars?: number
  source_complete?: boolean
  page_count?: number | null
  missing_text_pages?: number[]
}

export interface EditorActivity {
  activity_id: string
  stage: string
  title: string
  detail: string
  status: 'running' | 'completed' | 'failed'
  ts: number
}

export interface SessionBrief {
  session_id: string
  updated_at: number
  files: FileBrief[]
  assets: AssetBrief[]
  activity_count: number
  message_count: number
  plans: Record<string, { status: string; summary: string }>
}

export interface MissingInfo {
  key: string
  question: string
  kind: 'text' | 'choice'
  options: string[]
  required: boolean
}

export interface SourceEvidence {
  asset_id: string
  asset_name: string
  section_id: string
  section_heading: string
  start_page?: number | null
  end_page?: number | null
  mode: 'extract' | 'faithful_summary' | 'draft'
  coverage_complete: boolean
  notes: string
}

export interface BlockRange {
  file_id: string
  start: string
  end: string
}

export type TargetPosition = 'before' | 'after' | 'replace' | 'doc_start' | 'doc_end'

export interface Target {
  file_id: string
  anchor?: string | null
  position: TargetPosition
}

export interface PolishSpec {
  enabled: boolean
  instruction: string
}

export type Operation =
  | {
      op: 'copy_blocks' | 'move_blocks'
      source: BlockRange
      target: Target
      polish?: PolishSpec | null
    }
  | { op: 'delete_blocks'; source: BlockRange }
  | { op: 'polish_text'; source: BlockRange; instruction: string }
  | { op: 'replace_text'; file_id: string; find: string; replace: string; max_count: number }
  | { op: 'insert_paragraphs'; target: Target; texts: string[]; style_like?: string | null }
  | {
      op: 'insert_image'
      target: Target
      asset_id: string
      width_cm: number
      caption?: string | null
    }
  | { op: 'insert_table'; target: Target; title?: string | null; cells: string[][]; header: boolean }
  | { op: 'insert_toc'; target: Target; title?: string; levels?: string }
  | { op: 'insert_formula'; target: Target; latex: string; display: boolean }
  | { op: 'insert_footnote'; target: Target; text: string }
  | {
      op: 'insert_caption'
      target: Target
      seq_name: 'Figure' | 'Table'
      caption_text: string
      label?: string
      bookmarkable?: boolean
      bookmark_name?: string | null
    }
  | { op: 'text_to_table'; source: BlockRange; cells: string[][]; header: boolean }
  | { op: 'table_to_text'; file_id: string; table: string; texts: string[] }
  | {
      op: 'update_cells'
      file_id: string
      table: string
      updates: { row: number; col: number; text: string }[]
    }
  | { op: 'unmerge_table'; file_id: string; table: string }
  | {
      op: 'apply_format_preset'
      source: BlockRange
      preset: 'business' | 'office' | 'thesis'
      override?: { font?: string | null; size_pt?: number | null; line_spacing?: number | null } | null
    }

export interface EditPlan {
  summary: string
  operations: Operation[]
  missing_info: MissingInfo[]
  risk_notes: string
  source_evidence?: SourceEvidence[]
}

export interface ChatMessage {
  message_id: string
  role: 'user' | 'assistant'
  content: string
  plan_id?: string | null
  plan?: EditPlan
  plan_status?: string
  ts?: number
  /** 前端本地状态：流式中 */
  streaming?: boolean
  statusLine?: string
  executionSteps?: AgentExecutionStep[]
}

export interface AgentExecutionStep {
  id: string
  stage: string
  title: string
  detail: string
  status: 'running' | 'completed' | 'failed'
  timestamp: number
}

export interface AffectedFile {
  file_id: string
  new_version: number
}

export interface ExecutionJob {
  job_id: string
  session_id: string
  plan_id: string
  status: 'queued' | 'running' | 'succeeded' | 'failed'
  created_at: number
  updated_at: number
  affected_files: AffectedFile[]
  warnings: string[]
  error: string
}

export interface DiffStats {
  added: number
  removed: number
  changed: number
}

export interface DiffItem {
  kind: 'added' | 'removed' | 'changed' | 'unchanged'
  block_id?: string
  old_block_id?: string
  block_kind?: 'p' | 'tbl'
  old_text?: string
  new_text?: string
  text?: string
}

export interface DiffResponse {
  items: DiffItem[]
  stats: DiffStats
}
