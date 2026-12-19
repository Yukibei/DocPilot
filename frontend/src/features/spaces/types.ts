export type SpaceKind = 'personal' | 'department' | 'project'
export type SpaceRole = 'viewer' | 'editor' | 'manager'

export interface Space {
  id: string
  name: string
  kind: SpaceKind
  role: SpaceRole
}

export interface CurrentSpacePreference { current_space_id: string }
