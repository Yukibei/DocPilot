import type { CadAsset, SteelCadReport } from './cad/types'

export type { CadAsset, SteelCadReport } from './cad/types'

export interface KnowledgeStats {
  source_filename: string
  chunk_count: number
  indexed_count: number
}

export interface SectionNode {
  section_path: string[]
  chunk_count: number
}

export interface EvidenceView {
  chunk_id: string
  score: number
  section_path: string[]
  locator: string
  content_role: string
  reuse_policy: string
  requirement_kind: string
  text: string
  reusable: boolean
  needs_manual_review: boolean
}

export interface SearchResponse {
  question: string
  evidences: EvidenceView[]
}

export interface MediaView {
  media_id: string
  source_sha256: string
  media_kind: string
  content_type: string | null
  object_key: string | null
  section_path: string[]
  locator: string
  context_text: string
  extracted_text: string
  ocr_confidence: number | null
  score: number | null
}

export interface ChunkDetail {
  chunk_id: string
  section_path: string[]
  locator: string
  content_role: string
  reuse_policy: string
  requirement_kind: string
  normalized_text: string
  raw_text: string
}

export interface TagBucket {
  reuse_policy: string
  content_role: string
  requirement_kind: string
  chunk_count: number
}

export interface ProgressEvent {
  stage: string
  detail: string
  percent: number
}

export interface IngestionReport {
  source_filename: string
  normalized_filename: string
  chunk_count: number
  tagged_count: number
  indexed_points: number
  collection_count: number
  media_count: number
  media_indexed_points: number
  media_collection_count: number
  analysis: DocumentAnalysis
}

export type DocumentKind =
  | 'standard'
  | 'historical_technical_bid'
  | 'construction_method'
  | 'hazardous_project'
  | 'method'
  | 'patent'
  | 'paper'
  | 'other'

export interface DocumentEntity {
  key: string
  label: string
  value: string | null
  source_text: string | null
  confidence: number
  placeholder: string
}

export interface DocumentClassification {
  kind: DocumentKind
  label: string
  title: string
  keywords: string[]
  reasons: string[]
  confidence: number
}

export interface QualityIssue {
  code: string
  severity: 'critical' | 'warning' | 'info'
  message: string
  suggestion: string
}

export interface QualityReport {
  status: 'passed' | 'needs_review' | 'blocked'
  issue_count: number
  issues: QualityIssue[]
}

export interface CleaningSummary {
  source_block_count: number
  retained_block_count: number
  dropped_blank_paragraph_count: number
  navigation_block_count: number
  empty_table_count: number
  raw_character_count: number
  normalized_character_count: number
}

export interface DocumentAnalysis {
  schema_version: '1.0'
  classification: DocumentClassification
  entities: DocumentEntity[]
  chapter_count: number
  top_level_headings: string[]
  cleaning: CleaningSummary
  quality: QualityReport
}

export interface IntakeTask {
  task_id: string
  filename: string
  organization_id: string | null
  space_id: string | null
  created_by_user_id: string | null
  document_type: string
  status: string
  events: ProgressEvent[]
  report: IngestionReport | SteelCadReport | null
  cad_asset: CadAsset | null
  error: string | null
}

export interface PipelineStage {
  name: string
  detail: string
  metric: string
}

export interface LabelRule {
  order: number
  condition: string
  policy: string
  policy_label: string
}

export interface EvolutionStage {
  stage: string
  detail: string
  same_project_only: number
  quote_required: number
  adaptable_method: number
}

export interface DowngradedCase {
  chunk_id: string
  reason: string
}

export interface GuardRail {
  name: string
  mechanism: string
  enforced_by: string
}

export interface Methodology {
  pipeline: PipelineStage[]
  label_rules: LabelRule[]
  evolution: EvolutionStage[]
  downgraded_cases: DowngradedCase[]
  reviewed_count: number
  downgraded_count: number
  guardrails: GuardRail[]
}

export interface KnowledgeSourceView {
  source_sha256: string
  source_filename: string
  indexed_count: number
}

/** 七个执行阶段的中文名，与后端 ProgressEvent.stage 一一对应 */
export const STAGE_LABEL: Record<string, string> = {
  understanding: '理解任务',
  retrieving: '检索知识库',
  reading: '读取证据',
  drafting: '生成草稿',
  verifying: '事实核验',
  assembling: '组装文档',
  done: '完成',
  converting: '格式归一',
  parsing: '解析切片',
  tagging: '打标签',
  manifest: '生成清单',
  importing: '导入数据库',
  indexing: '建向量索引',
  classifying: '文档分类',
  entities: '实体抽取',
  quality: '质量校验',
  media: '媒体提取与 OCR',
  storing_media: '保存媒体对象',
  cad_parsing: 'CAD 图纸解析',
}

/** 复用策略的中文释义，面向新项目投标时决定证据能否直接引用 */
export const REUSE_POLICY_LABEL: Record<string, string> = {
  adaptable_method: '可迁移方法',
  quote_required: '需原文引用',
  same_project_only: '旧项目专属',
  resource_commitment: '资源承诺',
  credential_evidence: '资质业绩',
  structure_only: '仅结构',
}

export const CONTENT_ROLE_LABEL: Record<string, string> = {
  project_fact: '项目事实',
  requirement: '强制要求',
  resource: '资源配置',
  credential: '资质业绩',
  method: '施工方法',
  structure_only: '结构',
}
