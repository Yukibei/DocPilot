export type TenderPreviewStatus = 'processing' | 'succeeded'

export type TenderPreviewDocumentKind =
  | 'mandatory_clauses'
  | 'evaluation_chapter'
  | 'bid_draft'

export interface TenderPreviewDocument {
  kind: TenderPreviewDocumentKind
  filename: string
  download_url: string
}

export interface TenderPreviewTask {
  id: string
  title: string
  source_filename: string
  source_size_bytes: number
  status: TenderPreviewStatus
  progress: number
  stage: string
  elapsed_seconds: number
  total_duration_seconds: number
  next_release_seconds: number | null
  release_schedule_seconds: number[]
  created_at: string
  documents: TenderPreviewDocument[]
}
