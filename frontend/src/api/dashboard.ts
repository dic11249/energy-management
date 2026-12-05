import { http, type ApiResponse } from './http'
import type { MeterStatus } from './meters'

/** 首頁儀表板（admin），欄位說明見後端 app/schemas/dashboard.py。 */
export interface Dashboard {
  generated_at: string
  timezone: string
  rooms_total: number
  rooms_occupied: number
  tenants_active: number
  meters_total: number
  meters_online: number
  meters_offline: number
  meters_unassigned: number
  power_kw: number
  energy: { today: number; yesterday: number; this_month: number; last_month: number }
  hourly: { start: string; kwh: number }[]
  daily: { date: string; kwh: number }[]
  room_usage: {
    room_id: number
    room_name: string
    tenant_name: string | null
    meter_serial_no: string
    meter_status: MeterStatus
    power_kw: number | null
    this_month_kwh: number
  }[]
  alerts: {
    meter_id: number
    serial_no: string
    room_name: string
    reason: 'offline' | 'stale' | 'no_data'
    last_seen_at: string | null
  }[]
}

export async function getDashboard(): Promise<Dashboard> {
  const { data } = await http.get<ApiResponse<Dashboard>>('/dashboard')
  return data.data!
}
