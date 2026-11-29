import type { User } from './auth'
import { http, type ApiResponse } from './http'

export type Role = User['role']

export const ROLE_LABELS: Record<Role, string> = {
  admin: '管理者',
  member: '租客',
}

export interface UserRoom {
  room_id: number
  name: string
  move_in_at: string
}

export interface UserDetail extends User {
  current_room: UserRoom | null
  created_at: string
  updated_at: string
}

export interface UserFilters {
  q?: string
  role?: Role
  is_active?: boolean
}

export interface UserCreatePayload {
  email: string
  name: string
  phone: string | null
  role: Role
  password: string
}

export type UserUpdatePayload = Partial<Omit<UserCreatePayload, 'password'> & { is_active: boolean }>

export async function listUsers(filters: UserFilters = {}): Promise<UserDetail[]> {
  const params = Object.fromEntries(Object.entries(filters).filter(([, v]) => v !== '' && v != null))
  const { data } = await http.get<ApiResponse<UserDetail[]>>('/users', { params })
  return data.data ?? []
}

export async function createUser(payload: UserCreatePayload): Promise<UserDetail> {
  const { data } = await http.post<ApiResponse<UserDetail>>('/users', payload)
  return data.data!
}

export async function updateUser(id: number, payload: UserUpdatePayload): Promise<UserDetail> {
  const { data } = await http.patch<ApiResponse<UserDetail>>(`/users/${id}`, payload)
  return data.data!
}

export async function resetPassword(id: number, password: string): Promise<void> {
  await http.put(`/users/${id}/password`, { password })
}

export async function deleteUser(id: number): Promise<void> {
  await http.delete(`/users/${id}`)
}
