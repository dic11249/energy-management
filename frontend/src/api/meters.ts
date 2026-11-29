import { http, type ApiResponse } from './http'

export type MeterStatus = 'online' | 'offline' | 'unknown'

export const METER_STATUS: Record<MeterStatus, { label: string; type: 'success' | 'danger' | 'info' }> = {
  online: { label: '在線', type: 'success' },
  offline: { label: '離線', type: 'danger' },
  unknown: { label: '未知', type: 'info' },
}

export interface Meter {
  id: number
  serial_no: string
  name: string | null
  room: { id: number; name: string } | null
  status: MeterStatus
  last_seen_at: string | null
  created_at: string
  updated_at: string
}

export interface MeterFilters {
  q?: string
  status?: MeterStatus
  assigned?: boolean
}

export interface MeterPayload {
  serial_no: string
  name: string | null
  room_id: number | null
}

export async function listMeters(filters: MeterFilters = {}): Promise<Meter[]> {
  const params = Object.fromEntries(Object.entries(filters).filter(([, v]) => v !== '' && v != null))
  const { data } = await http.get<ApiResponse<Meter[]>>('/meters', { params })
  return data.data ?? []
}

export async function createMeter(payload: MeterPayload): Promise<Meter> {
  const { data } = await http.post<ApiResponse<Meter>>('/meters', payload)
  return data.data!
}

export async function updateMeter(id: number, payload: Partial<MeterPayload>): Promise<Meter> {
  const { data } = await http.patch<ApiResponse<Meter>>(`/meters/${id}`, payload)
  return data.data!
}

export async function deleteMeter(id: number): Promise<void> {
  await http.delete(`/meters/${id}`)
}
