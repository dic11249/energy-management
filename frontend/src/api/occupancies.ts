import { http, type ApiResponse } from './http'

export interface Occupancy {
  id: number
  room: { id: number; name: string }
  user: { id: number; name: string; email: string; is_active: boolean }
  move_in_at: string
  /** null 表示目前入住中 */
  move_out_at: string | null
  note: string | null
  created_at: string
  updated_at: string
}

export interface OccupancyFilters {
  room_id?: number
  user_id?: number
  current?: boolean
}

export interface MoveInPayload {
  room_id: number
  user_id: number
  /** ISO 8601（含時區）；不帶則為現在 */
  move_in_at?: string
  /** 帶的話為補登已遷出的歷史紀錄 */
  move_out_at?: string
  note?: string | null
}

export interface MoveOutPayload {
  move_out_at?: string
  note?: string | null
  deactivate_user?: boolean
}

export async function listOccupancies(filters: OccupancyFilters = {}): Promise<Occupancy[]> {
  const params = Object.fromEntries(Object.entries(filters).filter(([, v]) => v !== '' && v != null))
  const { data } = await http.get<ApiResponse<Occupancy[]>>('/occupancies', { params })
  return data.data ?? []
}

export async function moveIn(payload: MoveInPayload): Promise<Occupancy> {
  const { data } = await http.post<ApiResponse<Occupancy>>('/occupancies', payload)
  return data.data!
}

export async function moveOut(id: number, payload: MoveOutPayload): Promise<Occupancy> {
  const { data } = await http.post<ApiResponse<Occupancy>>(`/occupancies/${id}/move-out`, payload)
  return data.data!
}
