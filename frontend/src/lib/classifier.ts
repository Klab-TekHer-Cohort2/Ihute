import { isAxiosError } from 'axios'
import { api } from '@/lib/api'
import type { CropKey } from '@/types'

export interface ImagePrediction {
  crop: 'maize' | 'potato'
  prediction: string
  confidence: number
}

export function supportsImageClassification(crop: CropKey): crop is ImagePrediction['crop'] {
  return crop === 'maize' || crop === 'potato'
}

export async function classifyImage(photo: string): Promise<ImagePrediction> {
  const image = await fetch(photo).then((response) => response.blob())
  const form = new FormData()
  form.append('image', image, 'leaf.jpg')

  const { data } = await api.post<ImagePrediction>('/v1/predict', form)
  return data
}

export function classifierErrorKey(error: unknown): string {
  if (isAxiosError<{ code?: string }>(error)) {
    const code = error.response?.data?.code
    if (code === 'UNCERTAIN_PREDICTION') return 'farmer.report.errors.uncertain'
    if (code === 'MODEL_UNAVAILABLE') return 'farmer.report.errors.classifierUnavailable'
    if (code === 'FILE_TOO_LARGE') return 'farmer.report.errors.fileTooLarge'
    if (code === 'INVALID_IMAGE') return 'farmer.report.errors.notImage'
    if (!error.response) return 'farmer.report.errors.classifierUnreachable'
  }
  return 'farmer.report.errors.classifierFailed'
}
