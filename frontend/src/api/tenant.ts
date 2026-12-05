import { http, type ApiResponse } from './http'
import type { MeterReading, MeterStatus } from './meters'

/** 租客專區：目前入住的房間、電表與用電，欄位說明見後端 app/schemas/tenant.py。 */
export interface TenantRoom {
  room: { id: number; name: string; monthly_rent: number; description: string | null } | null
  move_in_at: string | null
  meter: {
    serial_no: string
    status: MeterStatus
    last_seen_at: string | null
    latest_reading: MeterReading | null
  } | null
  usage: {
    total_kwh: number
    rate: number
    month_start: string
    month_end: string
    this_month_kwh: number
    this_month_cost: number
    projected_month_kwh: number | null
    projected_month_cost: number | null
    today_hourly: { start: string; kwh: number }[] // 今天 0 時到目前這個小時
  } | null
}

export async function getMyRoom(): Promise<TenantRoom> {
  const { data } = await http.get<ApiResponse<TenantRoom>>('/me/room')
  return data.data!
}
