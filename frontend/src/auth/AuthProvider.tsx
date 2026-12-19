import { createContext, useContext, useEffect, useState } from 'react'
import { AUTH_UNAUTHORIZED_EVENT, ApiError } from '../api/http'
import { authApi } from './api'
import type { CurrentUser, LoginInput, PermissionCode } from './types'

interface AuthState {
  user: CurrentUser | null; permissions: PermissionCode[]; permissionsError: string | null; loading: boolean
  hasPermission(permission: PermissionCode): boolean
  login(input: LoginInput): Promise<void>; logout(): Promise<void>
}
const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null)
  const [permissions, setPermissions] = useState<PermissionCode[]>([])
  const [permissionsError, setPermissionsError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    let active = true
    authApi.me().then(async currentUser => {
      if (!active) return
      setUser(currentUser)
      setPermissions([])
      setPermissionsError(null)
      try {
        const response = await authApi.permissions(currentUser)
        if (active) setPermissions(response.permissions)
      } catch (error) {
        if (active && (!(error instanceof ApiError) || error.status !== 401)) {
          setPermissions([])
          setPermissionsError(error instanceof Error ? error.message : '权限加载失败')
        }
      }
    }).catch(() => undefined).finally(() => { if (active) setLoading(false) })
    const clear = () => { setUser(null); setPermissions([]); setPermissionsError(null) }
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, clear)
    return () => {
      active = false
      window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, clear)
    }
  }, [])
  const login = async (input: LoginInput) => {
    const currentUser = await authApi.login(input)
    setUser(currentUser)
    setPermissions([])
    setPermissionsError(null)
    try {
      const response = await authApi.permissions(currentUser)
      setPermissions(response.permissions)
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) {
        setPermissions([])
        setPermissionsError(error instanceof Error ? error.message : '权限加载失败')
      }
    }
  }
  const logout = async () => {
    await authApi.logout()
    setUser(null)
    setPermissions([])
    setPermissionsError(null)
  }
  const value: AuthState = {
    user, permissions, permissionsError, loading, login, logout,
    hasPermission: permission => permissions.includes(permission),
  }
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
export function useAuth(): AuthState {
  const value = useContext(AuthContext)
  if (!value) throw new Error('AuthProvider 缺失')
  return value
}
