import { http, type ApiResponse } from './http'

export type MeterStatus = 'online' | 'offline' | 'unknown'

export const METER_STATUS: Record<MeterStatus, { label: string; type: 'success' | 'danger' | 'info' }> = {
  online: { label: '在線', type: 'success' },
  offline: { label: '離線', type: 'danger' },
  unknown: { label: '未知', type: 'info' },
}

/** 一筆電表讀值。 */
export interface MeterReading {
  ts: string
  voltage: number // V
  current: number // A
  power: number // kW
  power_factor: number
  frequency: number // Hz
  energy_total: number // 累積度數 kWh
}

export interface Meter {
  id: number
  serial_no: string
  name: string | null
  room: { id: number; name: string } | null
  status: MeterStatus
  last_seen_at: string | null
  latest_reading: MeterReading | null // 只有列表與單一電表查詢會帶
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

export async function getMeter(id: number): Promise<Meter> {
  const { data } = await http.get<ApiResponse<Meter>>(`/meters/${id}`)
  return data.data!
}

/** 電表讀值，由舊到新；未指定 since 時後端預設最近 30 分鐘。 */
export async function listReadings(
  id: number,
  params: { since?: string; until?: string; limit?: number } = {},
): Promise<MeterReading[]> {
  const { data } = await http.get<ApiResponse<MeterReading[]>>(`/meters/${id}/readings`, { params })
  return data.data ?? []
}
