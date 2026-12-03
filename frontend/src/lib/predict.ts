import { isAxiosError } from 'axios'
import { api } from '@/lib/api'
import type { CropKey } from '@/types'

/** Crops the image model was trained on. Other crops skip the model. */
export const MODEL_CROPS: CropKey[] = ['maize', 'potato']

export const modelSupports = (crop: CropKey) => MODEL_CROPS.includes(crop)

/** Response of POST /api/v1/predict (backend/predict_routes.py). */
export interface Prediction {
  crop: string // "maize" | "potato"
  prediction: string // readable, e.g. "Late blight" or "Healthy"
  label: string // raw class name, e.g. "Potato___Late_blight" (sent to the IHUTE assistant)
  confidence: number // 0..1
}

export const isHealthy = (p: { label?: string; disease?: string }) =>
  /healthy/i.test(p.label ?? p.disease ?? '')

/** Sends the (already resized) photo to the image classifier. */
export async function predictPhoto(photoDataUrl: string): Promise<Prediction> {
  const blob = await (await fetch(photoDataUrl)).blob()
  const form = new FormData()
  form.append('image', blob, 'leaf.jpg')
  // The first request loads the model on the server, which can take a few seconds.
  const { data } = await api.post<Prediction>('/v1/predict', form, { timeout: 60_000 })
  return data
}

/** i18n key explaining why the photo could not be diagnosed. The report is then not sent. */
export function predictErrorKey(err: unknown): string {
  if (isAxiosError<{ code?: string }>(err)) {
    const code = err.response?.data?.code
    if (code === 'UNCERTAIN_PREDICTION') return 'farmer.report.errors.uncertain'
    if (code === 'MODEL_UNAVAILABLE') return 'farmer.report.errors.classifierUnavailable'
    if (code === 'FILE_TOO_LARGE') return 'farmer.report.errors.fileTooLarge'
    if (code === 'INVALID_IMAGE') return 'farmer.report.errors.notImage'
    if (!err.response) return 'farmer.report.errors.classifierUnreachable'
  }
  return 'farmer.report.errors.classifierFailed'
}
