import type { ComposerAttachment } from '../ChatComposer'

export function formatAttachmentSize(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

export function attachmentFiles(
  files: FileList | null,
  kind: ComposerAttachment['kind'],
): ComposerAttachment[] {
  if (!files) return []
  return Array.from(files).map(file => ({
    id: `${kind === '图片' ? 'image' : 'reference'}_${file.name}_${file.lastModified}_${file.size}`,
    kind,
    name: file.name,
    size: file.size,
    file,
  }))
}
