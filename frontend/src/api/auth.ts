import { http, type ApiResponse } from './http'

export interface Token {
  access_token: string
  token_type: string
  expires_in: number
}

export interface User {
  id: number
  email: string
  name: string
  phone: string | null
  role: 'admin' | 'member'
  is_active: boolean
}

/** 登入；依 OAuth2 規範以表單送出，username 填 email。回傳的 token 不包統一回應格式。 */
export async function login(email: string, password: string): Promise<Token> {
  const form = new URLSearchParams({ username: email, password })
  const { data } = await http.post<Token>('/auth/token', form)
  return data
}

export async function fetchMe(): Promise<User> {
  const { data } = await http.get<ApiResponse<User>>('/auth/me')
  return data.data!
}
