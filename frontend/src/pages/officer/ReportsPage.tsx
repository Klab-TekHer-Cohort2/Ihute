import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { Card, PageHeader } from '@/components/ui/Card'
import { cn } from '@/lib/utils'
import { listOfficerReports } from '@/lib/reports'
import { useAuthStore } from '@/stores/auth'
import { useDemoStore } from '@/stores/demo'
import type { FieldReport, ReportStatus } from '@/types'
import { ReportsTable } from './ReportsTable'

const TABS: (ReportStatus | 'all')[] = ['pending', 'needs_photo', 'verified', 'rejected', 'all']

export function ReportsPage() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const token = useAuthStore((s) => s.token)
  const demoReports = useDemoStore((s) => s.reports)
  const demoMode = token === 'demo-token'
  const [apiReports, setApiReports] = useState<FieldReport[]>([])
  const [loading, setLoading] = useState(!demoMode)
  const [loadError, setLoadError] = useState(false)

  useEffect(() => {
    if (demoMode || !token) return
    let cancelled = false
    listOfficerReports()
      .then((items) => {
        if (!cancelled) setApiReports(items)
      })
      .catch(() => {
        if (!cancelled) setLoadError(true)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [demoMode, token])

  const reports = demoMode ? demoReports : apiReports
  const raw = params.get('status')
  const status = (TABS as string[]).includes(raw ?? '') ? (raw as (typeof TABS)[number]) : 'pending'
  const rows = status === 'all' ? reports : reports.filter((r) => r.status === status)

  return (
    <div>
      <PageHeader title={t('officer.reports.title')} subtitle={t('officer.reports.subtitle')} />
      <div role="tablist" className="mb-4 flex gap-2 overflow-x-auto pb-1">
        {TABS.map((s) => {
          const count = s === 'all' ? reports.length : reports.filter((r) => r.status === s).length
          return (
            <button
              key={s}
              role="tab"
              aria-selected={status === s}
              onClick={() => setParams(s === 'pending' ? {} : { status: s }, { replace: true })}
              className={cn(
                'shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition',
                status === s ? 'bg-forest-900 text-white' : 'bg-white text-forest-700 hover:bg-brand-50',
              )}
            >
              {s === 'all' ? t('officer.reports.all') : t(`reportStatus.${s}`)}
              <span className="ml-2 opacity-70">{count}</span>
            </button>
          )
        })}
      </div>
      <Card>
        {loadError ? (
          <p role="alert" className="text-sm text-red-700">{t('officer.reports.loadError')}</p>
        ) : loading ? (
          <p role="status" className="text-sm text-forest-700">{t('common.loading')}</p>
        ) : (
          <ReportsTable key={status} reports={rows} />
        )}
      </Card>
    </div>
  )
}
