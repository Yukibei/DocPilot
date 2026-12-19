export interface CadEvidence {
  source_filename: string
  layout: string
  layer: string
  handle: string
  entity_type: string
  x: number
  y: number
}

export interface CadCoordinate {
  x: number
  y: number
}

export interface CadBounds {
  min_x: number
  min_y: number
  max_x: number
  max_y: number
}

export interface SteelTitleField {
  key: 'drawing_title' | 'drawing_number' | 'project_name' | 'other'
  value: string
  evidence: CadEvidence & { text: string }
}

export interface SteelAxis {
  axis_id: string
  axis_type: 'horizontal' | 'vertical' | 'unknown'
  label: string | null
  coordinate: number | null
  start: CadCoordinate
  end: CadCoordinate
  bounds: CadBounds
  evidence: CadEvidence
}

export interface SteelAxisGroup {
  group_id: string
  source_filename: string
  layout: string
  axis_ids: string[]
  horizontal_axis_ids: string[]
  vertical_axis_ids: string[]
  labels: string[]
  bounds: CadBounds
  drawing_title: string | null
  drawing_number: string | null
}

export type SteelMemberType =
  | 'column'
  | 'beam'
  | 'purlin'
  | 'brace'
  | 'steel_plate'
  | 'steel_frame'
  | 'unknown'

export interface SteelMemberCandidate {
  candidate_id: string
  member_type: SteelMemberType
  label: string | null
  section: string | null
  points: CadCoordinate[]
  bounds: CadBounds
  evidence: CadEvidence
  confidence: number
}

export interface SteelMember {
  member_id: string
  member_type: SteelMemberType
  source_filename: string
  layout: string
  labels: string[]
  section: string | null
  layers: string[]
  bounds: CadBounds
  candidate_ids: string[]
  evidence: CadEvidence[]
  entity_count: number
  confidence: number
}

export interface SteelCadReport {
  domain: 'steel_structure'
  schema_version: '2.0'
  parser_version: string
  source_filenames: string[]
  source_file_count: number
  title_fields: SteelTitleField[]
  axes: SteelAxis[]
  axis_groups: SteelAxisGroup[]
  member_candidates: SteelMemberCandidate[]
  members: SteelMember[]
  dimensions: Array<{
    dimension_type: 'linear' | 'aligned' | 'angular' | 'unknown'
    value_text: string | null
    evidence: CadEvidence
  }>
  welds: Array<{
    weld_type: string
    symbol_text: string | null
    evidence: CadEvidence & { text?: string }
  }>
  materials: Array<{
    material_text: string
    grade: string | null
    evidence: CadEvidence & { text: string }
  }>
  annotation_artifacts: string[]
  artifacts: string[]
  warnings: string[]
}

export interface CadDocumentAsset {
  id: string
  space_id: string
  original_filename: string
  content_type: string
  source_size_bytes: number
  source_sha256: string
  source_version_number: number
  current_analysis_version: number
  status: 'processing' | 'ready' | 'failed'
  error_message: string | null
  created_at: string
  updated_at: string
}

export interface CadAnalysisRun {
  id: string
  document_id: string
  version_number: number
  status: 'processing' | 'ready' | 'failed'
  schema_version: string | null
  parser_version: string | null
  drawing_count: number
  title_field_count: number
  axis_count: number
  axis_group_count: number
  member_candidate_count: number
  member_count: number
  dimension_count: number
  weld_count: number
  material_count: number
  review_required_count: number
  error_message: string | null
  created_at: string
  updated_at: string
}

export type CadArtifactType =
  | 'structured_report'
  | 'member_inventory'
  | 'member_annotations'
  | 'axis_annotations'

export interface CadArtifact {
  id: string
  analysis_run_id: string
  artifact_type: CadArtifactType
  filename: string
  content_type: string
  size_bytes: number
  sha256: string
  created_at: string
}

export interface CadAsset {
  document: CadDocumentAsset
  run: CadAnalysisRun
  artifacts: CadArtifact[]
}
