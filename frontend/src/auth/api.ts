import { http } from '../api/http'
import type { CurrentUser, EffectivePermissions, LoginInput } from './types'

export const authApi = {
  me: () => http<CurrentUser>('/api/v2/auth/me'),
  permissions: (user: CurrentUser) => http<EffectivePermissions>(
    `/api/v2/organizations/${user.organization_id}/users/${user.id}/permissions`,
  ),
  login: (input: LoginInput) => http<CurrentUser>('/api/v2/auth/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  }),
  logout: () => http<void>('/api/v2/auth/logout', { method: 'POST' }),
}
