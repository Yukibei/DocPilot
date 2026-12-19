export interface CurrentUser {
  id: string
  organization_id: string
  email: string
  display_name: string
}

export type PermissionCode =
  | 'document.view'
  | 'document.download'
  | 'document.edit'
  | 'document.ai_edit'
  | 'document.share'
  | 'approval.submit'
  | 'approval.review'
  | 'space.manage'

export interface EffectivePermissions { permissions: PermissionCode[] }

export interface LoginInput { username: string; password: string }
