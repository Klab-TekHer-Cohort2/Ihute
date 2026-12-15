import { isAxiosError } from 'axios'
import { api } from '@/lib/api'
import type { Alert, AlertLevel, AlertStatus, CropKey } from '@/types'

export interface AlertCluster {
  id: string
  crop: CropKey
  disease: string
  district: string
  sector: string
  reportCount: number
  averageConfidence: number | null
  level: AlertLevel
  status: string
  firstReportAt: string | null
  lastReportAt: string | null
}

interface ApiAlert {
  id: string
  clusterId: string | null
  crop: string
  title: string
  message: string
  symptoms: string | null
  measures: string | null
  district: string | null
  sector: string | null
  radiusKm: number
  level: AlertLevel
  status: AlertStatus
  draftedBy: string
  createdAt: string
  approvedAt: string | null
  sentAt: string | null
}

export interface AlertDraftInput {
  clusterId?: string
  crop: CropKey
  title: string
  message: string
  symptoms?: string
  measures?: string
  district?: string
  sector?: string
  radiusKm: number
  level: AlertLevel
}

function toAlert(alert: ApiAlert): Alert {
  const crops: CropKey[] = ['maize', 'beans', 'cassava', 'potato']
  const statuses: AlertStatus[] = ['draft', 'sent', 'dismissed']
  const levels: AlertLevel[] = [0, 1, 2, 3]
  if (!crops.includes(alert.crop as CropKey) || !statuses.includes(alert.status) || !levels.includes(alert.level)) {
    throw new Error('The alerts service returned an unsupported alert.')
  }
  return {
    id: alert.id,
    clusterId: alert.clusterId ?? undefined,
    crop: alert.crop as CropKey,
    title: alert.title,
    message: alert.message,
    sector: alert.sector ?? '',
    district: alert.district ?? '',
    radiusKm: alert.radiusKm,
    farmersReached: 0,
    reportIds: [],
    level: alert.level,
    status: alert.status,
    createdAt: alert.createdAt,
    sentAt: alert.sentAt ?? undefined,
    draftedBy: alert.draftedBy,
  }
}

export async function listOfficerAlerts(): Promise<Alert[]> {
  const { data } = await api.get<ApiAlert[]>('/alerts/officer')
  return data.map(toAlert)
}

export async function listFarmerAlerts(): Promise<Alert[]> {
  const { data } = await api.get<ApiAlert[]>('/alerts')
  return data.map(toAlert)
}

export async function listAlertClusters(): Promise<AlertCluster[]> {
  const { data } = await api.get<AlertCluster[]>('/alerts/clusters')
  const crops: CropKey[] = ['maize', 'beans', 'cassava', 'potato']
  const levels: AlertLevel[] = [0, 1, 2, 3]
  if (data.some((cluster) => !crops.includes(cluster.crop) || !levels.includes(cluster.level))) {
    throw new Error('The alerts service returned an unsupported cluster crop.')
  }
  return data
}

export async function createAlert(input: AlertDraftInput): Promise<Alert> {
  const { data } = await api.post<ApiAlert>('/alerts', input)
  return toAlert(data)
}

export async function updateAlert(id: string, input: AlertDraftInput): Promise<Alert> {
  const { data } = await api.patch<ApiAlert>(`/alerts/${encodeURIComponent(id)}`, input)
  return toAlert(data)
}

export async function approveAlert(id: string): Promise<Alert> {
  const { data } = await api.patch<ApiAlert>(`/alerts/${encodeURIComponent(id)}/approve`)
  return toAlert(data)
}

export async function dismissAlert(id: string): Promise<Alert> {
  const { data } = await api.patch<ApiAlert>(`/alerts/${encodeURIComponent(id)}/dismiss`)
  return toAlert(data)
}

export function alertErrorKey(error: unknown): string {
  if (isAxiosError(error)) {
    if (error.response?.status === 403) return 'alertForm.errors.permission'
    if (error.response?.status === 404) return 'alertForm.errors.notFound'
    if (error.response?.status === 409) return 'alertForm.errors.stale'
    if (!error.response || (error.response.status ?? 0) >= 500) return 'alertForm.errors.unavailable'
  }
  return 'alertForm.errors.generic'
}
