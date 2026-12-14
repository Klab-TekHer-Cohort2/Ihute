import { isAxiosError } from 'axios'
import { api } from '@/lib/api'
import type { CropKey, FieldReport, ReportStatus } from '@/types'

interface ApiReport {
  id: string
  farmerName: string
  crop: string
  description: string | null
  imageUrl: string | null
  predictedDisease: string | null
  confidence: number | null
  location: { lat: number; lng: number } | null
  district: string | null
  sector: string | null
  status: string
  confirmedDisease: string | null
  officerAdvice: string | null
  submittedAt: string
  reviewedAt: string | null
}

export interface ReportReviewInput {
  status: Extract<ReportStatus, 'verified' | 'rejected' | 'needs_photo'>
  confirmedDisease?: string
  officerAdvice?: string
}

function toFieldReport(report: ApiReport): FieldReport {
  const crops: CropKey[] = ['maize', 'beans', 'cassava', 'potato']
  const statuses: ReportStatus[] = ['pending', 'needs_photo', 'verified', 'rejected']
  if (!crops.includes(report.crop as CropKey) || !statuses.includes(report.status as ReportStatus)) {
    throw new Error('The reports service returned an unsupported report.')
  }

  return {
    id: report.id,
    farmerName: report.farmerName,
    crop: report.crop as CropKey,
    sector: report.sector ?? '',
    district: report.district ?? '',
    location: report.location ?? undefined,
    submittedAt: report.submittedAt,
    imageUrl: report.imageUrl ?? undefined,
    description: report.description ?? undefined,
    ai: report.predictedDisease && report.confidence !== null
      ? { disease: report.predictedDisease, confidence: report.confidence }
      : undefined,
    alternatives: [],
    status: report.status as ReportStatus,
    confirmedDisease: report.confirmedDisease ?? undefined,
    officerAdvice: report.officerAdvice ?? undefined,
    reviewedAt: report.reviewedAt ?? undefined,
  }
}

export async function submitReport(input: {
  crop: CropKey
  description: string
  photoDataUrl?: string
}): Promise<FieldReport> {
  const form = new FormData()
  form.append('crop', input.crop)
  if (input.description.trim()) form.append('description', input.description.trim())
  if (input.photoDataUrl) {
    const photo = await (await fetch(input.photoDataUrl)).blob()
    form.append('photo', photo, 'leaf.jpg')
  }
  const { data } = await api.post<ApiReport>('/reports', form, { timeout: 150_000 })
  return toFieldReport(data)
}

export async function listMyReports(): Promise<FieldReport[]> {
  const { data } = await api.get<ApiReport[]>('/reports/mine')
  return data.map(toFieldReport)
}

export async function listOfficerReports(status?: ReportStatus): Promise<FieldReport[]> {
  const { data } = await api.get<ApiReport[]>('/reports', { params: status ? { status } : undefined })
  return data.map(toFieldReport)
}

export async function getReport(id: string): Promise<FieldReport> {
  const { data } = await api.get<ApiReport>(`/reports/${encodeURIComponent(id)}`)
  return toFieldReport(data)
}

export async function reviewReport(id: string, input: ReportReviewInput): Promise<FieldReport> {
  const { data } = await api.patch<ApiReport>(`/reports/${encodeURIComponent(id)}/review`, input)
  return toFieldReport(data)
}

export function reportSubmitErrorKey(error: unknown): string {
  if (isAxiosError(error)) {
    const status = error.response?.status
    if (status === 413) return 'farmer.report.errors.fileTooLarge'
    if (status === 415 || status === 400) return 'farmer.report.errors.notImage'
    if (!error.response) return 'farmer.report.errors.classifierUnreachable'
  }
  return 'farmer.report.errors.classifierFailed'
}
