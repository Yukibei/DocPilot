import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/legacy-client'
import type { EditorActivity } from '../../types'

export function useEditorActivities(sid: string, polling: boolean) {
  const [activities, setActivities] = useState<EditorActivity[]>([])
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    const next = await api.getActivities(sid)
    setActivities(next)
    setLoading(false)
  }, [sid])

  useEffect(() => {
    setActivities([])
    setLoading(true)
    void refresh().catch(() => setLoading(false))
  }, [refresh])

  useEffect(() => {
    if (!polling) return
    const timer = window.setInterval(() => void refresh().catch(() => undefined), 2500)
    return () => window.clearInterval(timer)
  }, [polling, refresh])

  return { activities, loading, refresh }
}
