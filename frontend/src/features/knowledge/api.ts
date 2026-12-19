import { http } from '../../api/http'
import type {
  ChunkDetail,
  EvidenceView,
  IntakeTask,
  KnowledgeSourceView,
  KnowledgeStats,
  Methodology,
  MediaView,
  SearchResponse,
  SectionNode,
  TagBucket,
} from './types'
import type { DocumentIntakeType } from './intake/documentTypes'

const BASE = '/api/v2/knowledge'

export function createIntakeTask(
  file: File,
  documentType: DocumentIntakeType,
  spaceId?: string,
): Promise<IntakeTask> {
  const form = new FormData()
  form.append('file', file)
  form.append('document_type', documentType)
  if (spaceId) form.append('space_id', spaceId)
  return http<IntakeTask>(`${BASE}/intake/tasks`, { method: 'POST', body: form })
}

export function fetchIntakeTask(taskId: string): Promise<IntakeTask> {
  return http<IntakeTask>(`${BASE}/intake/tasks/${taskId}`)
}

export function cadArtifactUrl(
  spaceId: string,
  documentId: string,
  runId: string,
  artifactId: string,
): string {
  const query = new URLSearchParams({ space_id: spaceId })
  return `${BASE}/cad/documents/${documentId}/runs/${runId}/artifacts/${artifactId}/download?${query}`
}

export function cadSourceUrl(spaceId: string, documentId: string): string {
  const query = new URLSearchParams({ space_id: spaceId })
  return `${BASE}/cad/documents/${documentId}/source/download?${query}`
}

function sourceQuery(sourceSha256?: string): string {
  return sourceSha256 ? `?${new URLSearchParams({ source_sha256: sourceSha256 }).toString()}` : ''
}

export function fetchTags(sourceSha256?: string): Promise<TagBucket[]> {
  return http<TagBucket[]>(`${BASE}/tags${sourceQuery(sourceSha256)}`)
}

export function fetchSources(): Promise<KnowledgeSourceView[]> {
  return http<KnowledgeSourceView[]>(`${BASE}/sources`)
}

export function fetchMethodology(): Promise<Methodology> {
  return http<Methodology>(`${BASE}/methodology`)
}

export function fetchStats(sourceSha256?: string): Promise<KnowledgeStats> {
  return http<KnowledgeStats>(`${BASE}/stats${sourceQuery(sourceSha256)}`)
}

export function fetchSections(sourceSha256?: string): Promise<SectionNode[]> {
  return http<SectionNode[]>(`${BASE}/sections${sourceQuery(sourceSha256)}`)
}

export function fetchChunk(chunkId: string): Promise<ChunkDetail> {
  return http<ChunkDetail>(`${BASE}/chunks/${chunkId}`)
}

export function fetchSectionChunks(sectionPath: string[], sourceSha256?: string): Promise<EvidenceView[]> {
  const query = new URLSearchParams({ section_path: sectionPath.join(' > ') })
  if (sourceSha256) query.set('source_sha256', sourceSha256)
  return http<EvidenceView[]>(`${BASE}/chunks?${query.toString()}`)
}

export function searchEvidence(
  question: string,
  topK = 8,
  reusePolicies: string[] = [],
  sourceSha256s: string[] = [],
  contentRoles: string[] = [],
): Promise<SearchResponse> {
  return http<SearchResponse>(`${BASE}/search`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      question,
      top_k: topK,
      content_roles: contentRoles,
      reuse_policies: reusePolicies,
      source_sha256s: sourceSha256s,
    }),
  })
}

export function searchMedia(
  question: string,
  topK = 6,
  sourceSha256s: string[] = [],
): Promise<MediaView[]> {
  return http<MediaView[]>(`${BASE}/media/search`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, top_k: topK, source_sha256s: sourceSha256s }),
  })
}
