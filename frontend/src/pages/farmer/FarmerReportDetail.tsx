import { FileQuestion } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { ReportRagAdvice } from '@/components/ReportRagAdvice'
import { ReportStatusBadge } from '@/components/StatusBadge'
import { Card, EmptyState, PageHeader } from '@/components/ui/Card'
import { formatDateTime, firstName } from '@/lib/format'
import { isHealthy } from '@/lib/predict'
import { getReport } from '@/lib/reports'
import { formatConfidence } from '@/lib/utils'
import { useAuthStore } from '@/stores/auth'
import { useDemoStore } from '@/stores/demo'
import type { FieldReport } from '@/types'

export function FarmerReportDetail() {
  const { t, i18n } = useTranslation()
  const { id } = useParams()
  const user = useAuthStore((state) => state.user)
  const token = useAuthStore((state) => state.token)
  const demoMode = token === 'demo-token'
  const demoReport = useDemoStore((state) => state.reports.find((item) => item.id === id))
  const [apiResult, setApiResult] = useState<{ id: string; report: FieldReport | null; failed: boolean } | null>(null)

  useEffect(() => {
    if (demoMode || !id) return
    let cancelled = false
    getReport(id)
      .then((report) => {
        if (!cancelled) setApiResult({ id, report, failed: false })
      })
      .catch(() => {
        if (!cancelled) setApiResult({ id, report: null, failed: true })
      })
    return () => {
      cancelled = true
    }
  }, [demoMode, id])

  const report = demoMode ? demoReport : apiResult && apiResult.id === id ? apiResult.report : undefined
  const loading = !demoMode && Boolean(id) && apiResult?.id !== id

  if (loading) {
    return <p role="status" className="mx-auto max-w-3xl text-sm text-forest-700">{t('farmer.report.loading')}</p>
  }
  if (!demoMode && apiResult && apiResult.id === id && apiResult.failed) {
    return <p role="alert" className="mx-auto max-w-3xl rounded-xl bg-red-50 p-3 text-sm text-red-800">{t('farmer.report.loadError')}</p>
  }
  if (!report || !user || firstName(report.farmerName) !== firstName(user.fullName)) {
    return (
      <div className="mx-auto max-w-3xl">
        <EmptyState
          icon={FileQuestion}
          title={t('farmer.report.missingReport')}
          action={
            <Link to="/farmer" className="font-semibold text-brand-700 underline">
              {t('common.backHome')}
            </Link>
          }
        />
      </div>
    )
  }

  const ai = report.ai
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <PageHeader
        title={t('farmer.report.detailTitle', { id: report.id })}
        subtitle={t('farmer.report.detailSubtitle', {
          crop: t(`crops.${report.crop}`),
          date: formatDateTime(report.submittedAt),
        })}
        back={{ to: '/farmer', label: t('common.backHome') }}
        aside={<ReportStatusBadge status={report.status} />}
      />

      <Card>
        <h2 className="mb-3 font-semibold text-forest-900">{t('farmer.report.uploadedPhoto')}</h2>
        {report.imageUrl ? (
          <img
            src={report.imageUrl}
            alt={t('farmer.report.preview')}
            className="max-h-[28rem] w-full rounded-2xl object-contain"
          />
        ) : (
          <p className="text-sm text-forest-700">{t('farmer.report.model.noPhoto')}</p>
        )}
        {report.description && (
          <div className="mt-5">
            <h3 className="font-semibold text-forest-900">{t('farmer.report.description')}</h3>
            <p className="mt-2 whitespace-pre-line text-forest-800">{report.description}</p>
          </div>
        )}
      </Card>

      <Card>
        <h2 className="font-semibold text-forest-900">{t('farmer.report.prediction')}</h2>
        {ai ? (
          <>
            <p className="mt-2 text-xl font-bold text-forest-900">
              {isHealthy(ai) ? t('farmer.report.model.healthy') : ai.disease}
            </p>
            <div className="mt-4 flex items-center gap-3">
              <div
                className="h-2.5 flex-1 overflow-hidden rounded-full bg-cream-200"
                role="meter"
                aria-valuenow={Math.round(ai.confidence * 100)}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-label={t('farmer.report.confidence')}
              >
                <div className="h-full rounded-full bg-harvest-400" style={{ width: formatConfidence(ai.confidence) }} />
              </div>
              <span className="text-sm font-semibold text-forest-800">
                {t('farmer.report.confidence')}: {formatConfidence(ai.confidence)}
              </span>
            </div>
            <p className="mt-3 text-sm text-forest-600">{t('farmer.report.notConfirmed')}</p>
          </>
        ) : (
          <p className="mt-2 text-forest-700">
            {report.imageUrl ? t('farmer.report.model.analysisUnavailable') : t('farmer.report.model.noPhoto')}
          </p>
        )}
        {report.confirmedDisease && (
          <div className="mt-5 border-t border-cream-200 pt-4">
            <h3 className="font-semibold text-forest-900">{t('farmer.report.officerDecision')}</h3>
            <p className="mt-2 text-forest-800">{report.confirmedDisease}</p>
          </div>
        )}
      </Card>

      <ReportRagAdvice key={i18n.language} report={report} />

      {report.officerAdvice && (
        <Card>
          <h2 className="font-semibold text-forest-900">{t('farmer.report.officerAdvice')}</h2>
          <p className="mt-2 whitespace-pre-line text-forest-800">{report.officerAdvice}</p>
        </Card>
      )}
    </div>
  )
}
