import { isAxiosError } from 'axios'
import { api } from '@/lib/api'

const SAMPLE_RATE = 16_000
const MAX_RECORDING_BYTES = 10 * 1024 * 1024

export async function assistantVoiceHealth(): Promise<{ status: string }> {
  const { data } = await api.get<{ status: string }>('/voice/health', { timeout: 10_000 })
  return data
}

function wavBlob(samples: Float32Array): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2)
  const view = new DataView(buffer)
  const writeText = (offset: number, value: string) => {
    for (let i = 0; i < value.length; i += 1) view.setUint8(offset + i, value.charCodeAt(i))
  }

  writeText(0, 'RIFF')
  view.setUint32(4, 36 + samples.length * 2, true)
  writeText(8, 'WAVE')
  writeText(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, SAMPLE_RATE, true)
  view.setUint32(28, SAMPLE_RATE * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeText(36, 'data')
  view.setUint32(40, samples.length * 2, true)

  for (let i = 0; i < samples.length; i += 1) {
    const sample = Math.max(-1, Math.min(1, samples[i]))
    view.setInt16(44 + i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true)
  }
  return new Blob([buffer], { type: 'audio/wav' })
}

async function toMono16KhzWav(recording: Blob): Promise<Blob> {
  const context = new AudioContext()
  try {
    const decoded = await context.decodeAudioData(await recording.arrayBuffer())
    const targetLength = Math.ceil(decoded.length * SAMPLE_RATE / decoded.sampleRate)
    const mono = new Float32Array(decoded.length)
    for (let channel = 0; channel < decoded.numberOfChannels; channel += 1) {
      const channelData = decoded.getChannelData(channel)
      for (let i = 0; i < decoded.length; i += 1) mono[i] += channelData[i] / decoded.numberOfChannels
    }

    const resampled = new Float32Array(targetLength)
    const ratio = decoded.sampleRate / SAMPLE_RATE
    for (let i = 0; i < targetLength; i += 1) {
      const sourceIndex = i * ratio
      const left = Math.floor(sourceIndex)
      const right = Math.min(left + 1, mono.length - 1)
      const fraction = sourceIndex - left
      resampled[i] = mono[left] * (1 - fraction) + mono[right] * fraction
    }
    return wavBlob(resampled)
  } finally {
    await context.close()
  }
}

export async function transcribeAssistantRecording(recording: Blob): Promise<string> {
  const wav = await toMono16KhzWav(recording)
  if (wav.size > MAX_RECORDING_BYTES) throw new Error('recording_too_large')

  const form = new FormData()
  form.append('audio', wav, 'voice-question.wav')
  const { data } = await api.post<{ transcript: string }>('/voice/assistant/transcribe', form, {
    timeout: 150_000,
  })
  return data.transcript
}

export async function synthesizeAssistantAnswer(text: string): Promise<Blob> {
  const { data } = await api.post<Blob>(
    '/voice/assistant/synthesize',
    { text, speed: 1 },
    { responseType: 'blob', timeout: 150_000 },
  )
  return data
}

export function voiceErrorKey(error: unknown): string {
  if (error instanceof Error && error.message === 'recording_too_large') {
    return 'farmer.assistant.errors.recordingTooLarge'
  }
  if (isAxiosError(error)) {
    const status = error.response?.status
    if (status === 422) return 'farmer.assistant.errors.noSpeech'
    if (status === 413) return 'farmer.assistant.errors.recordingTooLarge'
    if (status === 503 || status === 502 || status === 504 || !error.response) {
      return 'farmer.assistant.errors.voiceUnavailable'
    }
  }
  return 'farmer.assistant.errors.voiceGeneric'
}
