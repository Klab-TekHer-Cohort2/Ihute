import { isAxiosError } from 'axios'
import { api } from '@/lib/api'
import type { DirectoryUser, UserRole } from '@/types'

export interface AdminOfficerInput {
  fullName: string
  phone?: string
  email?: string
  password: string
  district: string
  sector?: string
}

interface ApiAdminUser {
  id: string
  fullName: string
  phone: string | null
  email: string | null
  role: UserRole
  district: string | null
  sector: string | null
  active: boolean
  createdAt: string
}

function toDirectoryUser(user: ApiAdminUser): DirectoryUser {
  return {
    id: user.id,
    fullName: user.fullName,
    role: user.role,
    phone: user.phone ?? '',
    email: user.email ?? undefined,
    district: user.district ?? '',
    sector: user.sector ?? '',
    active: user.active,
    joinedAt: user.createdAt,
  }
}

export async function listAdminUsers(): Promise<DirectoryUser[]> {
  const { data } = await api.get<ApiAdminUser[]>('/admin/users')
  return data.map(toDirectoryUser)
}

export async function createAdminOfficer(input: AdminOfficerInput): Promise<DirectoryUser> {
  const { data } = await api.post<ApiAdminUser>('/admin/users', {
    ...input,
    role: 'officer',
    preferredLanguage: 'rw',
  })
  return toDirectoryUser(data)
}

export async function setAdminUserActive(id: string, active: boolean): Promise<void> {
  const action = active ? 'activate' : 'deactivate'
  await api.patch(`/admin/users/${encodeURIComponent(id)}/${action}`)
}

export function adminCreateErrorKey(error: unknown): string {
  if (isAxiosError(error)) {
    if (error.response?.status === 409) return 'admin.users.createErrors.duplicate'
    if (error.response?.status === 422) return 'admin.users.createErrors.invalid'
    if (!error.response || (error.response.status ?? 0) >= 500) return 'admin.users.createErrors.unavailable'
  }
  return 'admin.users.createErrors.generic'
}
