/** Виклики модуля identity: /auth/* і /me (контракт — docs/api/openapi.yaml). */

import { apiRequest } from './http'

export type Role = 'reader' | 'admin'
export type Tone = 'classic' | 'ironic'

export interface User {
  id: string
  email: string
  role: Role
  tone: Tone
  timezone: string
  createdAt: string
}

export interface AccessToken {
  accessToken: string
  tokenType: 'Bearer'
  expiresIn: number
}

export function register(email: string, password: string, timezone: string): Promise<User> {
  return apiRequest<User>('/auth/register', {
    method: 'POST',
    body: { email, password, timezone, privacyNoticeAccepted: true },
  })
}

export function login(email: string, password: string): Promise<AccessToken> {
  return apiRequest<AccessToken>('/auth/login', { method: 'POST', body: { email, password } })
}

export function refresh(): Promise<AccessToken> {
  return apiRequest<AccessToken>('/auth/refresh', { method: 'POST' })
}

export function logout(): Promise<void> {
  return apiRequest<void>('/auth/logout', { method: 'POST' })
}

export function getMe(): Promise<User> {
  return apiRequest<User>('/me', { auth: true })
}

export function updateMe(patch: Partial<Pick<User, 'tone' | 'timezone'>>): Promise<User> {
  return apiRequest<User>('/me', { method: 'PATCH', body: patch, auth: true })
}
