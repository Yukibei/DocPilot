import { http } from '../../api/http'
import type { CurrentSpacePreference, Space } from './types'

export const spacesApi = {
  list: () => http<Space[]>('/api/v2/spaces'),
  saveCurrent: (spaceId: string) => http<CurrentSpacePreference>(
    '/api/v2/users/me/preferences/current-space',
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ space_id: spaceId }),
    },
  ),
}
