import { Loader2, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AssistantAnswerText } from '@/components/AssistantAnswer'
import { Card } from '@/components/ui/Card'
import { askAssistant, assistantErrorKey, diagnoseAssistant, replyLanguage, type AssistantAnswer } from '@/lib/assistant'
import { isHealthy } from '@/lib/predict'
import type { FieldReport } from '@/types'

type AdviceResult =
  | { key: string; answer: AssistantAnswer }
  | { key: string; errorKey: string }

export function ReportRagAdvice({ report }: { report: FieldReport }) {
  const { t, i18n } = useTranslation()
  const [result, setResult] = useState<AdviceResult | null>(null)
  const lang = replyLanguage(i18n.language)

  const ai = report.ai && !isHealthy(report.ai) ? report.ai : undefined
  const diseaseLabel = ai ? (ai.label ?? ai.disease) : undefined
  const confidence = ai?.confidence
  const description = report.description
  const crop = report.crop
  const show = !!diseaseLabel || !!description
  const requestKey = JSON.stringify([report.id, diseaseLabel, confidence, description, crop, lang])

  useEffect(() => {
    if (!diseaseLabel && !description) return
    let cancelled = false
    const request = diseaseLabel
      ? diagnoseAssistant({ disease_label: diseaseLabel, confidence, crop, reply_language: lang })
      : askAssistant(`${crop}: ${description}`, lang)
    request
      .then((answer) => !cancelled && setResult({ key: requestKey, answer }))
      .catch((err) => !cancelled && setResult({ key: requestKey, errorKey: assistantErrorKey(err) }))
    return () => {
      cancelled = true
    }
  }, [requestKey, diseaseLabel, confidence, description, crop, lang])

  if (!show) return null

  const currentResult = result?.key === requestKey ? result : null
  return (
    <Card>
      <h3 className="flex items-center gap-2 font-semibold text-forest-900">
        <Sparkles className="size-4 text-harvest-500" />
        {t('farmer.assistant.adviceTitle')}
      </h3>
      <div className="mt-3 text-[15px] leading-relaxed text-forest-900" aria-live="polite">
        {currentResult && 'answer' in currentResult ? (
          <AssistantAnswerText data={currentResult.answer} />
        ) : currentResult && 'errorKey' in currentResult ? (
          <p className="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700">{t(currentResult.errorKey)}</p>
        ) : (
          <p className="flex items-center gap-2 text-sm text-forest-700">
            <Loader2 className="size-4 animate-spin" />
            {t('farmer.assistant.thinking')}
          </p>
        )}
      </div>
    </Card>
  )
}
