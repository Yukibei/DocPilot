import { App } from 'antd'
import { createContext, useContext, useEffect, useState } from 'react'
import { spacesApi } from './api'
import type { Space } from './types'

interface SpaceContextValue {
  spaces: Space[]
  currentSpace: Space | null
  loading: boolean
  switchingSpaceId: string | null
  switchSpace(spaceId: string): Promise<void>
}

const SpaceContext = createContext<SpaceContextValue | null>(null)

export function SpaceProvider({ children }: { children: React.ReactNode }) {
  const { message } = App.useApp()
  const [spaces, setSpaces] = useState<Space[]>([])
  const [currentSpace, setCurrentSpace] = useState<Space | null>(null)
  const [loading, setLoading] = useState(true)
  const [switchingSpaceId, setSwitchingSpaceId] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    spacesApi.list().then(items => {
      if (!active) return
      setSpaces(items)
      setCurrentSpace(items[0] ?? null)
    }).catch(() => {
      if (active) message.error('空间列表加载失败')
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [message])

  const switchSpace = async (spaceId: string) => {
    if (spaceId === currentSpace?.id || switchingSpaceId !== null) return
    const target = spaces.find(space => space.id === spaceId)
    if (!target) return
    setSwitchingSpaceId(spaceId)
    try {
      const saved = await spacesApi.saveCurrent(spaceId)
      if (saved.current_space_id !== target.id) throw new Error('空间偏好响应不一致')
      setCurrentSpace(target)
    } catch {
      message.error('空间切换失败，已保留当前空间')
    } finally {
      setSwitchingSpaceId(null)
    }
  }

  return <SpaceContext.Provider value={{
    spaces, currentSpace, loading, switchingSpaceId, switchSpace,
  }}>{children}</SpaceContext.Provider>
}

export function useSpace(): SpaceContextValue {
  const value = useContext(SpaceContext)
  if (!value) throw new Error('SpaceProvider 缺失')
  return value
}
