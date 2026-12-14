import { BellOff, MapPin, Users } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { CropIcon } from '@/components/CropIcon'
import { AlertLevelBadge } from '@/components/StatusBadge'
import { EmptyState, PageHeader } from '@/components/ui/Card'
import { timeAgo } from '@/lib/format'
import { listFarmerAlerts } from '@/lib/alerts'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/auth'
import { useDemoStore } from '@/stores/demo'
import { useEffect, useState } from 'react'
import type { Alert } from '@/types'

export function FarmerAlerts() {
  const { t } = useTranslation()
  const user = useAuthStore((s) => s.user)
  const token = useAuthStore((s) => s.token)
  const demoAlerts = useDemoStore((s) => s.alerts)
  const demoMode = token === 'demo-token'
  const [apiAlerts, setApiAlerts] = useState<Alert[]>([])
  const [loading, setLoading] = useState(!demoMode)
  const [loadError, setLoadError] = useState(false)

  useEffect(() => {
    if (demoMode || !token) return
    let cancelled = false
    listFarmerAlerts()
      .then((items) => {
        if (!cancelled) setApiAlerts(items)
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
  const sent = alerts
    .filter((a) => a.status === 'sent')
    .sort((a, b) => (b.sentAt ?? '').localeCompare(a.sentAt ?? ''))

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title={t('farmer.alerts.title')} subtitle={t('farmer.alerts.subtitle')} />

      {loadError ? (
        <p role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-800">{t('farmer.alerts.loadError')}</p>
      ) : loading ? (
        <p role="status" className="text-sm text-forest-700">{t('common.loading')}</p>
      ) : sent.length === 0 ? (
        <EmptyState icon={BellOff} title={t('farmer.alerts.empty')} />
      ) : (
        <ul className="space-y-4">
          {sent.map((a) => {
            const mine = a.sector === user?.sector
            return (
              <li key={a.id} className={cn('rounded-3xl p-5 sm:p-6', mine ? 'bg-harvest-100' : 'bg-white')}>
                <div className="flex items-start gap-4">
                  <CropIcon crop={a.crop} className="size-12" />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <h2 className={cn('text-xl font-bold', mine ? 'text-harvest-700' : 'text-forest-900')}>{a.title}</h2>
                      <AlertLevelBadge level={a.level} />
                    </div>
                    <p className="mt-1 flex flex-wrap items-center gap-x-3 text-sm text-forest-600">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="size-3.5" />
                        {demoMode
                          ? `${a.sector} · ${t('farmer.alerts.radius', { km: a.radiusKm })}`
                          : `${a.district} · ${a.sector}`}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <Users className="size-3.5" />
                        {t('farmer.alerts.verifiedBy')}
                      </span>
                      <span>{a.sentAt && timeAgo(a.sentAt)}</span>
                    </p>
                    <p className="mt-3 text-[17px] leading-relaxed text-forest-900">{a.message}</p>
                    {mine && <p className="mt-3 text-xs font-semibold text-harvest-700">{t('farmer.alerts.nearYou')}</p>}
                  </div>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
