import { useCallback, useEffect, useRef, useState } from 'react'
import { tenderPreviewApi } from './api'
import type { TenderPreviewTask } from './types'

const previewTaskKey = (spaceId: string) => `docpilot.tenderPreview.${spaceId}`

interface TenderPreviewState {
  task: TenderPreviewTask | null
  uploading: boolean
  error: string | null
  submit(file: File): Promise<void>
  reset(): void
}

export function useTenderPreview(spaceId: string | undefined): TenderPreviewState {
  const [task, setTask] = useState<TenderPreviewTask | null>(null)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const generation = useRef(0)

  const reset = useCallback(() => {
    generation.current += 1
    if (spaceId) localStorage.removeItem(previewTaskKey(spaceId))
    setTask(null)
    setError(null)
    setUploading(false)
  }, [spaceId])

  const submit = useCallback(async (file: File) => {
    if (!spaceId) throw new Error('请先选择工作空间')
    const current = generation.current + 1
    generation.current = current
    setUploading(true)
    setError(null)
    setTask(null)
    try {
      const created = await tenderPreviewApi.create(spaceId, file)
      if (generation.current === current) {
        setTask(created)
        localStorage.setItem(previewTaskKey(spaceId), created.id)
      }
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : '上传失败'
      if (generation.current === current) setError(message)
    } finally {
      if (generation.current === current) setUploading(false)
    }
  }, [spaceId])

  useEffect(() => {
    if (!spaceId || task) return
    const taskId = localStorage.getItem(previewTaskKey(spaceId))
    if (!taskId) return
    const current = generation.current
    tenderPreviewApi.get(spaceId, taskId).then(restored => {
      if (generation.current === current) setTask(restored)
    }).catch(() => localStorage.removeItem(previewTaskKey(spaceId)))
  }, [spaceId, task])

  useEffect(() => {
    if (!spaceId || !task || task.status === 'succeeded') return
    const current = generation.current
    const timer = window.setInterval(() => {
      tenderPreviewApi.get(spaceId, task.id).then(next => {
        if (generation.current === current) setTask(next)
      }).catch(reason => {
        if (generation.current !== current) return
        setError(reason instanceof Error ? reason.message : '任务状态查询失败')
        window.clearInterval(timer)
      })
    }, 900)
    return () => window.clearInterval(timer)
  }, [spaceId, task?.id, task?.status])

  return { task, uploading, error, submit, reset }
}
