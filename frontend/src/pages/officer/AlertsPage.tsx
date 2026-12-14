import { CheckCircle2, Megaphone, Plus, Users } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router-dom'
import { CropIcon } from '@/components/CropIcon'
import { AlertLevelBadge, AlertStatusBadge } from '@/components/StatusBadge'
import { EmptyState, PageHeader } from '@/components/ui/Card'
import { listAlertClusters, listOfficerAlerts } from '@/lib/alerts'
import { timeAgo } from '@/lib/format'
import { useAuthStore } from '@/stores/auth'
import { useDemoStore } from '@/stores/demo'
import type { AlertCluster } from '@/lib/alerts'
import type { Alert } from '@/types'

export function AlertsPage() {
  const { t } = useTranslation()
  const location = useLocation()
  const token = useAuthStore((s) => s.token)
  const demoMode = token === 'demo-token'
  const flash = (location.state as { flash?: 'sent' | 'draft'; reach?: number } | null) ?? null
  const demoAlerts = useDemoStore((s) => s.alerts)
  const [apiAlerts, setApiAlerts] = useState<Alert[]>([])
  const [clusters, setClusters] = useState<AlertCluster[]>([])
  const [loading, setLoading] = useState(!demoMode)
  const [loadError, setLoadError] = useState(false)

  useEffect(() => {
    if (demoMode || !token) return
    let cancelled = false
    Promise.all([listOfficerAlerts(), listAlertClusters()])
      .then(([alerts, items]) => {
        if (cancelled) return
        setApiAlerts(alerts)
        setClusters(items)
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

  const alerts = demoMode ? demoAlerts : apiAlerts
  const drafts = alerts.filter((a) => a.status === 'draft')
  const sent = alerts.filter((a) => a.status === 'sent')
  const dismissed = alerts.filter((a) => a.status === 'dismissed')

  return (
    <div>
      <PageHeader
        title={t('officer.alerts.title')}
        subtitle={t('officer.alerts.subtitle')}
        aside={
          <Link to="/officer/alerts/new" className="inline-flex h-12 items-center gap-2 rounded-2xl bg-brand-600 px-5 font-semibold text-white hover:bg-brand-700">
            <Plus className="size-5" />
            {t('officer.alerts.new')}
          </Link>
        }
      />

      {flash?.flash && (
        <div role="status" className="mb-5 flex items-center gap-3 rounded-2xl bg-brand-100 p-4 text-forest-900">
          <CheckCircle2 className="size-5 text-brand-600" />
          {flash.flash === 'sent'
            ? flash.reach !== undefined ? t('officer.alerts.flashSent', { count: flash.reach }) : t('officer.alerts.flashPublished')
            : t('officer.alerts.flashDraft')}
        </div>
      )}

      {loadError ? (
        <p role="alert" className="mb-5 rounded-xl bg-red-50 p-3 text-sm text-red-800">{t('alertForm.loadError')}</p>
      ) : loading ? (
        <p role="status" className="mb-5 text-sm text-forest-700">{t('common.loading')}</p>
      ) : (
        <>
          {!demoMode && (
            <section className="mb-8">
              <h2 className="mb-3 text-lg font-semibold text-forest-900">{t('officer.alerts.clusters')}</h2>
              {clusters.length === 0 ? (
                <p className="rounded-2xl bg-cream-100 p-4 text-sm text-forest-700">{t('officer.alerts.noClusters')}</p>
              ) : (
                <ul className="space-y-3">
                  {clusters.map((cluster) => (
                    <li key={cluster.id}>
                      <Link
                        to={`/officer/alerts/new?cluster=${encodeURIComponent(cluster.id)}`}
                        className="flex items-center gap-4 rounded-3xl bg-white p-4 ring-1 ring-transparent transition hover:ring-brand-200 sm:p-5"
                      >
                        <CropIcon crop={cluster.crop} className="size-12" />
                        <div className="min-w-0 flex-1">
                          <p className="font-semibold text-forest-900">{cluster.disease} · {cluster.sector}</p>
                          <p className="text-sm text-forest-600">{t('officer.alerts.clusterCount', { count: cluster.reportCount })} · {cluster.district}</p>
                        </div>
                        <AlertLevelBadge level={cluster.level} />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          <Section title={t('officer.alerts.drafts')} count={drafts.length}>
            {drafts.length === 0 ? (
              <EmptyState icon={Megaphone} title={t('officer.alerts.noDrafts')} />
            ) : (
              drafts.map((a) => <AlertRow key={a.id} alert={a} />)
            )}
          </Section>

          <Section title={t('officer.alerts.sent')} count={sent.length}>
            {sent.map((a) => <AlertRow key={a.id} alert={a} />)}
          </Section>
          {dismissed.length > 0 && (
            <Section title={t('officer.alerts.dismissed')} count={dismissed.length}>
              {dismissed.map((a) => <AlertRow key={a.id} alert={a} />)}
            </Section>
          )}
        </>
      )}
    </div>
  )
}

function Section({ title, count, children }: { title: string; count: number; children: React.ReactNode }) {
  return (
    <section className="mb-8">
      <h2 className="mb-3 text-lg font-semibold text-forest-900">
        {title} <span className="text-forest-600">({count})</span>
      </h2>
      <div className="space-y-3">{children}</div>
    </section>
  )
}

function AlertRow({ alert: a }: { alert: import('@/types').Alert }) {
  const { t } = useTranslation()
  const row = (
    <>
      <CropIcon crop={a.crop} className="size-12" />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <p className="font-semibold text-forest-900">{a.title}</p>
          <AlertLevelBadge level={a.level} />
        </div>
        <p className="mt-0.5 truncate text-sm text-forest-600">{a.message}</p>
        <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-forest-600">
          <span>
            {a.draftedBy === 'demo' ? `${a.sector} · ${a.radiusKm} km` : `${a.district} · ${a.sector}`}
          </span>
          {a.farmersReached > 0 && <span className="inline-flex items-center gap-1">
            <Users className="size-3" />
            {t('alertForm.reach', { count: a.farmersReached })}
          </span>}
          <span>{timeAgo(a.sentAt ?? a.createdAt)}</span>
        </p>
      </div>
      <AlertStatusBadge status={a.status} />
    </>
  )
  return a.status === 'dismissed'
    ? <div className="flex items-center gap-4 rounded-3xl bg-white p-4 sm:p-5">{row}</div>
    : <Link to={`/officer/alerts/${a.id}`} className="flex items-center gap-4 rounded-3xl bg-white p-4 ring-1 ring-transparent transition hover:ring-brand-200 sm:p-5">{row}</Link>
}
