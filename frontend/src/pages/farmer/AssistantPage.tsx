import { LoaderCircle, Mic, MicOff, Send, Sparkles, Square, Volume2 } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { AssistantAnswerText } from '@/components/AssistantAnswer'
import { PageHeader } from '@/components/ui/Card'
import { askAssistant, assistantErrorKey, assistantHealth, replyLanguage, type AssistantAnswer, type ReplyLanguage } from '@/lib/assistant'
import { cn } from '@/lib/utils'
import { assistantVoiceHealth, synthesizeAssistantAnswer, transcribeAssistantRecording, voiceErrorKey } from '@/lib/voice'
import { useAuthStore } from '@/stores/auth'

interface Message {
  id: number
  from: 'me' | 'bot'
  text: string
  data?: AssistantAnswer // IHUTE answer (bot only)
  replyLanguage?: ReplyLanguage
  error?: boolean
}

const TOPICS = ['armyworm', 'potatoDisease', 'potatoStorage', 'beansCare'] as const
const MAX_RECORDING_MS = 120_000

export function AssistantPage() {
  const { t, i18n } = useTranslation()
  const [messages, setMessages] = useState<Message[]>(() => [{ id: 0, from: 'bot', text: t('farmer.assistant.welcome') }])
  const [input, setInput] = useState('')
  const [typing, setTyping] = useState(false)
  const [recording, setRecording] = useState(false)
  const [requestingMic, setRequestingMic] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [voiceError, setVoiceError] = useState<string | null>(null)
  const [synthesizingId, setSynthesizingId] = useState<number | null>(null)
  const [playingId, setPlayingId] = useState<number | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const recordTimerRef = useRef<number | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const audioUrlRef = useRef<string | null>(null)
  const mountedRef = useRef(true)
  const endRef = useRef<HTMLDivElement>(null)
  const [health, setHealth] = useState<string | null>(null)
  const [voiceHealth, setVoiceHealth] = useState<'checking' | 'ready' | 'not_configured' | 'offline'>('checking')
  const token = useAuthStore((state) => state.token)
  const canUseVoice = Boolean(token && token !== 'demo-token')
  const recordingSupported = typeof navigator !== 'undefined'
    && Boolean(navigator.mediaDevices?.getUserMedia)
    && typeof MediaRecorder !== 'undefined'

  useEffect(() => {
    assistantHealth()
      .then((h) => setHealth(h.status))
      .catch(() => setHealth('offline'))
    assistantVoiceHealth()
      .then((h) => setVoiceHealth(h.status === 'configured' ? 'ready' : 'not_configured'))
      .catch(() => setVoiceHealth('offline'))
  }, [])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, typing])

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      if (recordTimerRef.current !== null) window.clearTimeout(recordTimerRef.current)
      const recorder = recorderRef.current
      if (recorder && recorder.state !== 'inactive') {
        recorder.onstop = null
        recorder.stop()
      }
      streamRef.current?.getTracks().forEach((track) => track.stop())
      audioRef.current?.pause()
      if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current)
    }
  }, [])

  const playAnswer = async (message: Message) => {
    if (synthesizingId !== null) return
    if (playingId === message.id) {
      audioRef.current?.pause()
      audioRef.current = null
      setPlayingId(null)
      if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current)
      audioUrlRef.current = null
      return
    }

    audioRef.current?.pause()
    if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current)
    audioRef.current = null
    audioUrlRef.current = null
    setPlayingId(null)
    setVoiceError(null)
    setSynthesizingId(message.id)
    try {
      const blob = await synthesizeAssistantAnswer(message.text)
      if (!mountedRef.current) return
      const audioUrl = URL.createObjectURL(blob)
      const audio = new Audio(audioUrl)
      audioUrlRef.current = audioUrl
      audioRef.current = audio
      audio.onended = () => {
        audioRef.current = null
        if (mountedRef.current) setPlayingId(null)
        if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current)
        audioUrlRef.current = null
      }
      audio.onerror = () => {
        audioRef.current = null
        if (mountedRef.current) {
          setPlayingId(null)
          setVoiceError('farmer.assistant.errors.voiceGeneric')
        }
        if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current)
        audioUrlRef.current = null
      }
      await audio.play()
      if (mountedRef.current) setPlayingId(message.id)
    } catch (error) {
      if (mountedRef.current) setVoiceError(voiceErrorKey(error))
    } finally {
      if (mountedRef.current) setSynthesizingId(null)
    }
  }

  /** Sends a question to RAG; voice questions receive a spoken Kinyarwanda answer. */
  const ask = async (text: string, speakResponse = false) => {
    const q = text.trim()
    if (!q || typing) return
    const language = speakResponse ? 'rw' : replyLanguage(i18n.language)
    setMessages((m) => [...m, { id: Date.now(), from: 'me', text: q }])
    setInput('')
    setTyping(true)
    try {
      const data = await askAssistant(q, language)
      const answer: Message = {
        id: Date.now() + 1,
        from: 'bot',
        text: data.answer,
        data,
        replyLanguage: language,
      }
      setMessages((m) => [...m, answer])
      if (speakResponse && !['english', 'english_notice'].includes(data.answer_mode ?? '')) {
        await playAnswer(answer)
      }
    } catch (err) {
      setMessages((m) => [...m, { id: Date.now() + 1, from: 'bot', text: t(assistantErrorKey(err)), error: true }])
    } finally {
      setTyping(false)
    }
  }

  const stopRecording = () => {
    if (recordTimerRef.current !== null) {
      window.clearTimeout(recordTimerRef.current)
      recordTimerRef.current = null
    }
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
  }

  const startRecording = async () => {
    if (!recordingSupported || !canUseVoice || typing || transcribing || requestingMic) return
    setVoiceError(null)
    setRequestingMic(true)
    let stream: MediaStream | null = null
    try {
      const acquiredStream = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream = acquiredStream
      if (!mountedRef.current) {
        acquiredStream.getTracks().forEach((track) => track.stop())
        return
      }
      streamRef.current = acquiredStream
      const mimeType = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/webm']
        .find((type) => MediaRecorder.isTypeSupported(type))
      const recorder = new MediaRecorder(acquiredStream, mimeType ? { mimeType } : undefined)
      recorderRef.current = recorder
      chunksRef.current = []
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunksRef.current.push(event.data)
      }
      recorder.onstop = async () => {
        acquiredStream.getTracks().forEach((track) => track.stop())
        streamRef.current = null
        recorderRef.current = null
        if (!mountedRef.current) return
        setRecording(false)
        const recordingBlob = new Blob(chunksRef.current, { type: recorder.mimeType })
        chunksRef.current = []
        if (!recordingBlob.size) {
          setVoiceError('farmer.assistant.errors.noSpeech')
          return
        }
        setTranscribing(true)
        try {
          const transcript = await transcribeAssistantRecording(recordingBlob)
          if (mountedRef.current) await ask(transcript, true)
        } catch (error) {
          if (mountedRef.current) setVoiceError(voiceErrorKey(error))
        } finally {
          if (mountedRef.current) setTranscribing(false)
        }
      }
      recorder.start()
      setRecording(true)
      recordTimerRef.current = window.setTimeout(stopRecording, MAX_RECORDING_MS)
    } catch (error) {
      stream?.getTracks().forEach((track) => track.stop())
      streamRef.current = null
      const denied = error instanceof DOMException && error.name === 'NotAllowedError'
      if (mountedRef.current) {
        setVoiceError(denied ? 'farmer.assistant.errors.micPermission' : 'farmer.assistant.errors.voiceGeneric')
      }
    } finally {
      if (mountedRef.current) setRequestingMic(false)
    }
  }

  const toggleRecording = () => {
    if (recording) stopRecording()
    else void startRecording()
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    ask(input)
  }

  return (
    <div className="mx-auto flex max-w-3xl flex-col">
      <PageHeader title={t('farmer.assistant.title')} subtitle={t('farmer.assistant.subtitle')} />
      {health && (
        <p className="-mt-2 mb-3 flex items-center gap-2 text-sm text-forest-700">
          <span className={cn('size-2.5 rounded-full', health === 'ready' ? 'bg-brand-500' : health === 'offline' ? 'bg-red-500' : 'bg-harvest-400')} />
          {t(`farmer.assistant.status.${['ready', 'loading', 'offline'].includes(health) ? health : 'limited'}`)}
        </p>
      )}

      <div className="flex min-h-[50vh] flex-col gap-3 rounded-3xl bg-white p-4 sm:p-6" aria-live="polite">
        {messages.map((m) => (
          <div
            key={m.id}
            className={cn(
              'max-w-[85%] whitespace-pre-line rounded-2xl px-4 py-3 text-[15px] leading-relaxed',
              m.from === 'me'
                ? 'ml-auto rounded-br-md bg-brand-600 text-white'
                : m.error
                  ? 'rounded-bl-md bg-red-50 text-red-800'
                  : 'rounded-bl-md bg-brand-50 text-forest-900',
            )}
          >
            <div>{m.data ? <AssistantAnswerText data={m.data} /> : m.text}</div>
            {canUseVoice && m.data && m.replyLanguage === 'rw' && !['english', 'english_notice'].includes(m.data.answer_mode ?? '') && (
                <button
                  type="button"
                  onClick={() => void playAnswer(m)}
                  disabled={voiceHealth !== 'ready' || synthesizingId !== null}
                  aria-label={t(playingId === m.id ? 'farmer.assistant.stopAudio' : 'farmer.assistant.playAudio')}
                  className="mt-2 inline-flex min-h-11 items-center gap-2 rounded-xl px-2 text-sm font-medium text-brand-800 hover:bg-brand-100 disabled:opacity-50"
                >
                  {synthesizingId === m.id
                    ? <LoaderCircle className="size-5 animate-spin" />
                    : playingId === m.id
                      ? <Square className="size-4 fill-current" />
                      : <Volume2 className="size-5" />}
                  {t(synthesizingId === m.id ? 'farmer.assistant.preparingAudio' : playingId === m.id ? 'farmer.assistant.stopAudio' : 'farmer.assistant.playAudio')}
                </button>
            )}
          </div>
        ))}
        {typing && (
          <div className="flex items-center gap-3 self-start rounded-2xl rounded-bl-md bg-brand-50 px-4 py-4" aria-label={t('farmer.assistant.typing')}>
            <span className="flex gap-1">
              {[0, 1, 2].map((i) => (
                <span key={i} className="size-2 animate-bounce rounded-full bg-brand-400" style={{ animationDelay: `${i * 120}ms` }} />
              ))}
            </span>
            <span className="text-sm text-forest-700">{t('farmer.assistant.thinking')}</span>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        {TOPICS.map((k) => (
          <button
            key={k}
            onClick={() => ask(t(`farmer.assistant.suggestions.${k}`))}
            disabled={typing}
            className="inline-flex items-center gap-1.5 rounded-full bg-white px-3.5 py-2 text-sm text-forest-800 ring-1 ring-brand-200 hover:ring-brand-400"
          >
            <Sparkles className="size-3.5 text-harvest-500" />
            {t(`farmer.assistant.suggestions.${k}`)}
          </button>
        ))}
      </div>

      <form onSubmit={submit} className="sticky bottom-24 mt-4 flex gap-2 md:bottom-4">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={t('farmer.assistant.placeholder')}
          aria-label={t('farmer.assistant.placeholder')}
          className="h-14 min-w-0 flex-1 rounded-2xl border border-brand-200 bg-white px-5 text-[15px] outline-none focus:border-brand-500 focus:ring-4 focus:ring-brand-200/60"
        />
        {recordingSupported && canUseVoice && (
          <button
            type="button"
            onClick={toggleRecording}
            disabled={voiceHealth !== 'ready' || typing || transcribing || requestingMic || playingId !== null || synthesizingId !== null}
            aria-pressed={recording}
            aria-label={t(recording ? 'farmer.assistant.stopMic' : 'farmer.assistant.mic')}
            className={cn(
              'grid size-14 shrink-0 place-items-center rounded-2xl transition',
              recording ? 'bg-harvest-400 text-forest-900' : 'bg-[#f6e9d3] text-forest-900 hover:bg-[#f1dfc0]',
              (typing || transcribing) && 'cursor-not-allowed opacity-50',
            )}
          >
            {recording
              ? <MicOff className="size-6" />
              : requestingMic
                ? <LoaderCircle className="size-6 animate-spin" />
                : <Mic className="size-6" />}
          </button>
        )}
        <button
          type="submit"
          disabled={!input.trim() || typing || recording || transcribing}
          aria-label={t('farmer.assistant.send')}
          className="grid size-14 shrink-0 place-items-center rounded-2xl bg-brand-600 text-white transition hover:bg-brand-700 disabled:opacity-40"
        >
          <Send className="size-5" />
        </button>
      </form>
      <p className="mt-2 text-sm text-forest-600">
        {t(!canUseVoice
          ? 'farmer.assistant.voiceNeedsAccount'
          : !recordingSupported
            ? 'farmer.assistant.voiceUnsupported'
            : voiceHealth === 'checking'
              ? 'farmer.assistant.voiceChecking'
              : voiceHealth === 'not_configured'
                ? 'farmer.assistant.voiceSetupRequired'
                : voiceHealth === 'offline'
                  ? 'farmer.assistant.voiceOffline'
                  : recording
                    ? 'farmer.assistant.recording'
                    : 'farmer.assistant.voiceHint')}
      </p>
      {transcribing && <p role="status" className="mt-2 text-sm text-forest-700">{t('farmer.assistant.transcribing')}</p>}
      {voiceError && <p role="alert" className="mt-2 rounded-xl bg-red-50 p-3 text-sm text-red-800">{t(voiceError)}</p>}
    </div>
  )
}
