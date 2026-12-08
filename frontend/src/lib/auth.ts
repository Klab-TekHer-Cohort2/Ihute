import { isAxiosError } from 'axios'
import { api } from '@/lib/api'
import type { User, UserRole } from '@/types'

interface ApiUser {
  id: string
  fullName: string
  phone: string | null
  email: string | null
  role: UserRole
  district: string | null
  sector: string | null
  preferredLanguage: 'rw' | 'en'
}

interface ApiAuthResponse {
  user: ApiUser
  token: string
}

export interface AuthSession {
  user: User
  token: string
}

export interface RegistrationInput {
  fullName: string
  phone?: string
  email?: string
  password: string
  district: string
  sector: string
  preferredLanguage: 'rw' | 'en'
}

function toSession(response: ApiAuthResponse): AuthSession {
  return {
    user: {
      id: response.user.id,
      fullName: response.user.fullName,
      role: response.user.role,
      preferredLanguage: response.user.preferredLanguage,
      phone: response.user.phone ?? undefined,
      district: response.user.district ?? undefined,
      sector: response.user.sector ?? undefined,
    },
    token: response.token,
  }
}

export async function signIn(identifier: string, password: string): Promise<AuthSession> {
  const { data } = await api.post<ApiAuthResponse>('/auth/login', { identifier, password })
  return toSession(data)
}

export async function registerFarmer(input: RegistrationInput): Promise<AuthSession> {
  const { data } = await api.post<ApiAuthResponse>('/auth/register', input)
  return toSession(data)
}

export function authErrorKey(error: unknown): string {
  if (isAxiosError(error)) {
    const status = error.response?.status
    if (status === 401) return 'auth.errors.invalidCredentials'
    if (status === 409) return 'auth.errors.accountExists'
    if (status === 422) return 'auth.errors.invalidData'
    if (!error.response || status === 503) return 'auth.errors.unavailable'
  }
  return 'auth.errors.generic'
}
