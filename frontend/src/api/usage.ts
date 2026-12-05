import { http, type ApiResponse } from './http'

/** 區間用電統計（admin），欄位說明見後端 app/schemas/usage.py。 */
export type Granularity = 'hour' | 'day' | 'month'

export const GRANULARITY_LABELS: Record<Granularity, string> = {
  hour: '每小時',
  day: '每日',
  month: '每月',
}

export interface UsageBucket {
  start: string
  end: string
  kwh: number
}

export interface MeterUsage {
  meter_id: number
  meter_serial_no: string
  room_id: number | null
  room_name: string | null
  tenant_name: string | null
  kwh: number
  share: number
}

export interface Usage {
  since: string
  until: string
  granularity: Granularity
  timezone: string
  total_kwh: number
  meter_count: number
  series: UsageBucket[]
  meters: MeterUsage[]
}

export interface OccupancyUsage {
  occupancy_id: number
  room_id: number
  room_name: string
  user_id: number
  tenant_name: string
  move_in_at: string
  move_out_at: string | null
  start: string
  end: string
  meter_serial_no: string | null
  kwh: number | null
}

export interface UsageQuery {
  since: string
  until: string
  room_id?: number[]
}

// room_id 要送成 room_id=1&room_id=2（FastAPI 的 list 參數格式），不是 axios 預設的 room_id[]=1
const paramsSerializer = { indexes: null }

export async function getUsage(query: UsageQuery & { granularity: Granularity }): Promise<Usage> {
  const { data } = await http.get<ApiResponse<Usage>>('/usage', { params: query, paramsSerializer })
  return data.data!
}

export async function getOccupancyUsage(query: UsageQuery & { user_id?: number }): Promise<OccupancyUsage[]> {
  const { data } = await http.get<ApiResponse<OccupancyUsage[]>>('/usage/occupancies', {
    params: query,
    paramsSerializer,
  })
  return data.data ?? []
}
