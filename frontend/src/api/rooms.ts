import { http, type ApiResponse } from './http'
import type { MeterStatus } from './meters'

export interface RoomMeter {
  id: number
  serial_no: string
  status: MeterStatus
}

export interface RoomTenant {
  user_id: number
  name: string
  move_in_at: string
}

export interface Room {
  id: number
  name: string
  monthly_rent: number
  description: string | null
  meter: RoomMeter | null
  current_tenant: RoomTenant | null
  created_at: string
  updated_at: string
}

export interface RoomPayload {
  name: string
  monthly_rent: number
  description: string | null
}

export async function listRooms(q?: string): Promise<Room[]> {
  const { data } = await http.get<ApiResponse<Room[]>>('/rooms', { params: { q: q || undefined } })
  return data.data ?? []
}

export async function createRoom(payload: RoomPayload): Promise<Room> {
  const { data } = await http.post<ApiResponse<Room>>('/rooms', payload)
  return data.data!
}

export async function updateRoom(id: number, payload: Partial<RoomPayload>): Promise<Room> {
  const { data } = await http.patch<ApiResponse<Room>>(`/rooms/${id}`, payload)
  return data.data!
}

export async function deleteRoom(id: number): Promise<void> {
  await http.delete(`/rooms/${id}`)
}
