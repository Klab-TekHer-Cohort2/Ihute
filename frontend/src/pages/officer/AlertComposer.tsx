import { Check, FileQuestion, MapPin, Save, Send, ShieldCheck, Volume2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { CropIcon } from '@/components/CropIcon'
import { AlertStatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/Button'
import { Card, EmptyState, PageHeader } from '@/components/ui/Card'
import { Select } from '@/components/ui/Field'
import { alertErrorKey, approveAlert, createAlert, dismissAlert, listAlertClusters, listOfficerAlerts, updateAlert } from '@/lib/alerts'
import { CROPS, DEMO_DISTRICT, SECTORS, estimateReach } from '@/lib/demo-data'
import { listOfficerReports } from '@/lib/reports'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/auth'
import { useDemoStore } from '@/stores/demo'
import type { AlertCluster, AlertDraftInput } from '@/lib/alerts'
import type { Alert, AlertLevel, CropKey, FieldReport } from '@/types'

const RADII = [1, 3, 5, 10]
const SMS_LEN = 160
const MAX_LEN = SMS_LEN * 2

export function AlertComposer() {
  const { id } = useParams()
  const token = useAuthStore((s) => s.token)
  const [params] = useSearchParams()
  const key = `${id ?? 'new'}:${params.toString()}`
  return token === 'demo-token'
    ? <ComposerInner key={key} id={id} />
    : <ApiComposer key={key} id={id} />
}

function ApiComposer({ id }: { id?: string }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const user = useAuthStore((s) => s.user)
  const [alerts, setAlerts] = useState<Alert[] | null>(null)
  const [clusters, setClusters] = useState<AlertCluster[]>([])
  const [loadError, setLoadError] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [checks, setChecks] = useState([false, false])
  const [tried, setTried] = useState(false)
  const [selectedClusterId, setSelectedClusterId] = useState('')
  const [crop, setCrop] = useState<CropKey>('maize')
  const [sector, setSector] = useState('')
  const [level, setLevel] = useState<AlertLevel>(2)
  const [title, setTitle] = useState('')
  const [message, setMessage] = useState(t('alertForm.defaultMessage'))
  const clusterId = params.get('cluster') ?? ''
  const reportId = params.get('report')

  useEffect(() => {
    let cancelled = false
    Promise.all([
      listOfficerAlerts(),
      listAlertClusters(),
      reportId ? listOfficerReports() : Promise.resolve([] as FieldReport[]),
    ])
      .then(([items, clusterItems, reportItems]) => {
        if (cancelled) return
        const existingAlert = items.find((item) => item.id === id)
        const sourceCluster = clusterItems.find((item) => item.id === (existingAlert?.clusterId ?? clusterId))
        const sourceReport = reportItems.find((item) => item.id === reportId)
        setAlerts(items)
        setClusters(clusterItems)
        setSelectedClusterId(existingAlert?.clusterId ?? clusterId)
        if (existingAlert) {
          setCrop(existingAlert.crop)
          setSector(existingAlert.sector)
          setLevel(existingAlert.level)
          setTitle(existingAlert.title)
          setMessage(existingAlert.message)
        } else {
          setCrop(sourceCluster?.crop ?? sourceReport?.crop ?? 'maize')
          setSector(sourceCluster?.sector ?? sourceReport?.sector ?? user?.sector ?? '')
          setLevel(sourceCluster?.level ?? 2)
          setTitle(sourceCluster?.disease ?? sourceReport?.confirmedDisease ?? sourceReport?.ai?.disease ?? '')
        }
      })
      .catch(() => {
        if (!cancelled) setLoadError(true)
      })
    return () => {
      cancelled = true
    }
  }, [clusterId, id, reportId, user?.district, user?.sector])

  const existing = alerts?.find((item) => item.id === id)
  const cluster = clusters.find((item) => item.id === selectedClusterId)

  const initialLoading = alerts === null && !loadError
  if (initialLoading) {
    return <p role="status" className="text-sm text-forest-700">{t('alertForm.loading')}</p>
  }
  if (loadError || (id && !existing)) {
    return (
      <EmptyState
        icon={FileQuestion}
        title={loadError ? t('alertForm.loadError') : t('alertForm.notFound')}
        action={<Link to="/officer/alerts" className="font-semibold text-brand-700 underline">{t('alertForm.back')}</Link>}
      />
    )
  }

  const readOnly = existing?.status !== undefined && existing.status !== 'draft'
  const sectorOptions = [...new Set([user?.sector, ...clusters.map((item) => item.sector)].filter((value): value is string => Boolean(value)))]
  const errors = {
    title: title.trim().length < 3,
    message: message.trim().length < 10,
    area: !cluster && (!user?.district || !sector.trim()),
  }
  const valid = !errors.title && !errors.message && !errors.area
  const canApprove = valid && checks.every(Boolean) && !busy
  const input: AlertDraftInput = {
    clusterId: cluster?.id,
    crop,
    title: title.trim(),
    message: message.trim(),
    district: cluster?.district ?? user?.district,
    sector: cluster?.sector ?? sector,
    radiusKm: 5,
    level,
  }

  const saveDraft = async () => {
    setTried(true)
    setError(null)
    if (!valid) return
    setBusy(true)
    try {
      if (id) await updateAlert(id, input)
      else await createAlert(input)
      navigate('/officer/alerts', { state: { flash: 'draft' } })
    } catch (err) {
      setError(alertErrorKey(err))
    } finally {
      setBusy(false)
    }
  }

  const approve = async () => {
    setTried(true)
    setError(null)
    if (!canApprove) return
    setBusy(true)
    try {
      const saved = id ? await updateAlert(id, input) : await createAlert(input)
      await approveAlert(saved.id)
      navigate('/officer/alerts', { state: { flash: 'sent' } })
    } catch (err) {
      setError(alertErrorKey(err))
    } finally {
      setBusy(false)
    }
  }

  const dismiss = async () => {
    if (!id) return
    setBusy(true)
    setError(null)
    try {
      await dismissAlert(id)
      navigate('/officer/alerts')
    } catch (err) {
      setError(alertErrorKey(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <PageHeader
        back={{ to: '/officer/alerts', label: t('alertForm.back') }}
        title={t('alertForm.title')}
        aside={<AlertStatusBadge status={existing?.status ?? 'draft'} />}
      />
      {cluster && (
        <p className="mb-4 rounded-xl bg-harvest-100 p-3 text-sm text-forest-900">
          {t('officer.alerts.clusterCount', { count: cluster.reportCount })} · {cluster.disease} · {cluster.sector}
        </p>
      )}
      <div className="grid gap-5 xl:grid-cols-[1.5fr_1fr]">
        <Card className="space-y-5">
          <fieldset disabled={readOnly || busy} className="space-y-4">
            <label className="block text-sm text-forest-700">
              {t('alertForm.cluster')}
              <Select value={selectedClusterId} onChange={(event) => {
                setSelectedClusterId(event.target.value)
                const selected = clusters.find((item) => item.id === event.target.value)
                if (!selected) return
                setCrop(selected.crop)
                setSector(selected.sector)
                setLevel(selected.level)
                setTitle(`${selected.disease} · ${t(`crops.${selected.crop}`)}`)
              }} className="mt-1.5 h-12 bg-cream-50">
                <option value="">{t('alertForm.noCluster')}</option>
                {clusters.map((item) => (
                  <option key={item.id} value={item.id}>{item.disease} · {item.sector} ({item.reportCount})</option>
                ))}
              </Select>
            </label>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-sm text-forest-700">
                {t('alertForm.crop')}
                <Select disabled={Boolean(cluster)} value={crop} onChange={(event) => setCrop(event.target.value as CropKey)} className="mt-1.5 h-12 bg-cream-50">
                  {CROPS.map((item) => <option key={item} value={item}>{t(`crops.${item}`)}</option>)}
                </Select>
              </label>
              <label className="block text-sm text-forest-700">
                {t('alertForm.sector')}
                {sectorOptions.length > 0 ? (
                  <Select disabled={Boolean(cluster)} value={sector} onChange={(event) => setSector(event.target.value)} className="mt-1.5 h-12 bg-cream-50">
                    {!sectorOptions.includes(sector) && sector && <option value={sector}>{sector}</option>}
                    {sectorOptions.map((item) => <option key={item} value={item}>{item}</option>)}
                  </Select>
                ) : (
                  <input value={sector} onChange={(event) => setSector(event.target.value)} className="mt-1.5 h-12 w-full rounded-xl border border-brand-200 bg-cream-50 px-3" />
                )}
                {tried && errors.area && <p className="mt-1 text-xs text-red-700">{t('alertForm.areaError')}</p>}
              </label>
            </div>
            <div>
              <label htmlFor="alert-title" className="block text-sm text-forest-700">{t('alertForm.titleLabel')}</label>
              <input id="alert-title" value={title} onChange={(event) => setTitle(event.target.value)} className="mt-1.5 h-12 w-full rounded-xl border border-brand-200 bg-cream-50 px-3" />
              {tried && errors.title && <p className="mt-1 text-xs text-red-700">{t('alertForm.titleError')}</p>}
            </div>
            <div>
              <label htmlFor="alert-message" className="block text-sm text-forest-700">{t('alertForm.messageLabel')}</label>
              <textarea id="alert-message" rows={5} value={message} onChange={(event) => setMessage(event.target.value)} className="mt-1.5 w-full rounded-xl border border-brand-200 bg-cream-50 p-3" />
              {tried && errors.message && <p className="mt-1 text-xs text-red-700">{t('alertForm.messageError')}</p>}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <p className="mb-1.5 text-sm text-forest-700">{t('alertForm.level')}</p>
                <div className="flex gap-2">
                  {([1, 2, 3] as AlertLevel[]).map((item) => (
                    <button key={item} type="button" disabled={Boolean(cluster)} onClick={() => setLevel(item)} aria-pressed={level === item} className={cn('rounded-lg px-4 py-2 font-semibold', level === item ? 'bg-forest-900 text-white' : 'bg-cream-100 text-forest-700')}>{item}</button>
                  ))}
                </div>
              </div>
            </div>
          </fieldset>
          {error && <p role="alert" className="text-sm text-red-700">{t(error)}</p>}
          <div className="flex flex-col gap-3 sm:flex-row">
            <Button disabled={busy || readOnly} variant="secondary" onClick={() => void saveDraft()} className="h-12 flex-1">
              <Save className="size-4" />{t('alertForm.saveDraft')}
            </Button>
            {id && existing?.status === 'draft' && (
              <Button disabled={busy} variant="ghost" onClick={() => void dismiss()} className="h-12 flex-1">{t('alertForm.dismiss')}</Button>
            )}
          </div>
        </Card>
        <div className="space-y-5">
          <div className="rounded-3xl bg-brand-100 p-5">
            <h2 className="text-xl font-semibold text-forest-900">{t('alertForm.preview')}</h2>
            <div className="mt-4 rounded-2xl bg-harvest-100 p-5">
              <div className="flex items-start justify-between gap-3">
                <span className="rounded-lg bg-white px-2.5 py-1 text-xs font-semibold text-harvest-700">{t(readOnly ? 'alertStatus.sent' : 'alertForm.awaiting')}</span>
                <CropIcon crop={crop} className="size-12" />
              </div>
              <p className="mt-3 break-words text-2xl font-bold text-harvest-700">{title || '—'}</p>
              <p className="mt-1 text-sm text-harvest-700">{input.district} · {sector}</p>
              <p className="mt-4 whitespace-pre-line break-words text-[17px] leading-relaxed text-forest-900">{message}</p>
            </div>
          </div>
          {!readOnly && (
            <Card>
              <h2 className="text-xl font-semibold text-forest-900">{t('alertForm.confirmFirst')}</h2>
              <div className="mt-4 space-y-3">
                {[0, 1].map((index) => (
                  <label key={index} className="flex cursor-pointer items-center gap-3 text-sm text-forest-900">
                    <input type="checkbox" checked={checks[index]} onChange={(event) => setChecks((current) => current.map((value, position) => position === index ? event.target.checked : value))} className="size-5 accent-brand-600" />
                    {t(`alertForm.check${index + 1}`)}
                  </label>
                ))}
              </div>
              <Button disabled={!canApprove} onClick={() => void approve()} className="mt-6 h-14 w-full">
                <Send className="size-5" />{t('alertForm.send')}
              </Button>
              {!canApprove && <p className="mt-2 text-xs text-forest-600">{t('alertForm.completeForm')}</p>}
            </Card>
          )}
        </div>
      </div>
      <div className="mt-5 flex items-start gap-4 rounded-3xl bg-brand-100 p-5">
        <ShieldCheck className="size-6 shrink-0 text-forest-700" />
        <p className="text-sm text-forest-700">{t('alertForm.footerBody')}</p>
      </div>
    </div>
  )
}

function ComposerInner({ id }: { id?: string }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const reports = useDemoStore((s) => s.reports)
  const existing = useDemoStore((s) => (id ? s.alerts.find((a) => a.id === id) : undefined))
  const saveAlert = useDemoStore((s) => s.saveAlert)

  // Prefill from a verified report when coming from the review screen.
  const fromReport = reports.find((r) => r.id === params.get('report'))
  const [crop, setCrop] = useState<CropKey>(existing?.crop ?? fromReport?.crop ?? 'maize')
  const [sector, setSector] = useState(existing?.sector ?? fromReport?.sector ?? SECTORS[0])
  const [radiusKm, setRadius] = useState(existing?.radiusKm ?? 5)
  const [level, setLevel] = useState<AlertLevel>(existing?.level ?? 2)
  const [title, setTitle] = useState(
    existing?.title ?? (fromReport
        ? [fromReport.confirmedDisease ?? fromReport.ai?.disease, t(`crops.${fromReport.crop}`)].filter(Boolean).join(' · ')
        : ''),
  )
  const [message, setMessage] = useState(existing?.message ?? t('alertForm.defaultMessage'))
  const [linked, setLinked] = useState<string[]>(existing?.reportIds ?? (fromReport ? [fromReport.id] : []))
  const [checks, setChecks] = useState([false, false])
  const [tried, setTried] = useState(false)

  if (id && !existing) {
    return <EmptyState icon={FileQuestion} title={t('alertForm.notFound')} action={<Link to="/officer/alerts" className="font-semibold text-brand-700 underline">{t('alertForm.back')}</Link>} />
  }
  const readOnly = existing?.status === 'sent'

  const verified = reports.filter((r) => r.status === 'verified' && r.crop === crop)
  const reach = estimateReach(radiusKm)
  const sms = Math.max(1, Math.ceil(message.length / SMS_LEN))
  const errors = {
    title: !title.trim() ? t('auth.errors.required') : undefined,
    message: !message.trim() ? t('auth.errors.required') : message.length > MAX_LEN ? t('alertForm.tooLong', { max: MAX_LEN }) : undefined,
    reports: linked.length === 0 ? t('alertForm.needReport') : undefined,
  }
  const valid = !errors.title && !errors.message && !errors.reports
  const canSend = valid && checks.every(Boolean)

  const build = (status: Alert['status']) => ({
    id,
    crop,
    sector,
    district: DEMO_DISTRICT,
    radiusKm,
    level,
    title: title.trim(),
    message: message.trim(),
    reportIds: linked,
    farmersReached: reach,
    status,
    sentAt: status === 'sent' ? new Date().toISOString() : undefined,
  })

  const saveDraft = () => {
    setTried(true)
    if (!title.trim()) return
    saveAlert(build('draft'))
    navigate('/officer/alerts', { state: { flash: 'draft' } })
  }
  const send = () => {
    setTried(true)
    if (!canSend) return
    saveAlert(build('sent'))
    navigate('/officer/alerts', { state: { flash: 'sent', reach } })
  }

  const toggleLinked = (rid: string) => setLinked((l) => (l.includes(rid) ? l.filter((x) => x !== rid) : [...l, rid]))

  return (
    <div>
      <PageHeader
        back={{ to: '/officer/alerts', label: t('alertForm.back') }}
        title={t('alertForm.title')}
        aside={<AlertStatusBadge status={existing?.status ?? 'draft'} />}
      />

      <div className="grid gap-5 xl:grid-cols-[1.5fr_1fr]">
        <Card className="space-y-6">
          <fieldset disabled={readOnly} className="space-y-6">
            {/* 01 */}
            <section>
              <h2 className="text-xl font-semibold text-forest-900">
                <span className="mr-3">01</span>
                {t('alertForm.s1')}
              </h2>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <div className="relative">
                  <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2">
                    <CropIcon crop={crop} className="size-8" />
                  </span>
                  <Select
                    aria-label={t('alertForm.crop')}
                    value={crop}
                    onChange={(e) => {
                      setCrop(e.target.value as CropKey)
                      setLinked([])
                    }}
                    className="h-14 bg-cream-100 pl-14 font-semibold"
                  >
                    {CROPS.map((c) => (
                      <option key={c} value={c}>
                        {t(`crops.${c}`)}
                      </option>
                    ))}
                  </Select>
                </div>
                <div className="grid grid-cols-[1fr_auto] gap-2">
                  <div className="relative">
                    <MapPin className="pointer-events-none absolute left-3.5 top-1/2 size-5 -translate-y-1/2 text-forest-700" />
                    <Select aria-label={t('alertForm.sector')} value={sector} onChange={(e) => setSector(e.target.value)} className="h-14 bg-cream-100 pl-11">
                      {SECTORS.map((s) => (
                        <option key={s}>{s}</option>
                      ))}
                    </Select>
                  </div>
                  <Select aria-label={t('alertForm.radius')} value={radiusKm} onChange={(e) => setRadius(Number(e.target.value))} className="h-14 w-28 bg-cream-100">
                    {RADII.map((r) => (
                      <option key={r} value={r}>
                        {r} km
                      </option>
                    ))}
                  </Select>
                </div>
              </div>
              <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
                <p className="text-sm text-forest-600">{t('alertForm.reach', { count: reach })}</p>
                <div className="flex items-center gap-2 text-sm">
                  <span className="text-forest-600">{t('alertForm.level')}</span>
                  {([1, 2, 3] as AlertLevel[]).map((l) => (
                    <button
                      key={l}
                      type="button"
                      onClick={() => setLevel(l)}
                      aria-pressed={level === l}
                      className={cn(
                        'rounded-lg px-3 py-1 font-semibold transition',
                        level === l ? 'bg-forest-900 text-white' : 'bg-cream-100 text-forest-700 hover:bg-cream-200',
                      )}
                      title={t(`alertLevel.${l}`)}
                    >
                      {l}
                    </button>
                  ))}
                </div>
              </div>
            </section>

            <hr className="border-cream-200" />

            {/* 02 */}
            <section>
              <h2 className="text-xl font-semibold text-forest-900">
                <span className="mr-3">02</span>
                {t('alertForm.s2')}
              </h2>
              <label htmlFor="al-title" className="mt-4 block text-sm text-forest-700">
                {t('alertForm.titleLabel')}
              </label>
              <input
                id="al-title"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                aria-invalid={(tried && !!errors.title) || undefined}
                className={cn(
                  'mt-1.5 h-12 w-full rounded-xl border bg-cream-100 px-4 text-[15px] text-forest-900 outline-none focus:border-brand-500 focus:ring-4 focus:ring-brand-200/60',
                  tried && errors.title ? 'border-red-400' : 'border-transparent',
                )}
              />
              {tried && errors.title && <p className="mt-1 text-xs text-red-700">{errors.title}</p>}

              <div className="mt-4 flex items-baseline justify-between">
                <label htmlFor="al-msg" className="text-sm text-forest-700">
                  {t('alertForm.messageLabel')}
                </label>
                <span className={cn('text-xs tabular-nums', message.length > MAX_LEN ? 'text-red-700' : 'text-forest-600')}>
                  {message.length}/{MAX_LEN} · {t('alertForm.sms', { count: sms })}
                </span>
              </div>
              <textarea
                id="al-msg"
                rows={4}
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                aria-invalid={(tried && !!errors.message) || undefined}
                className={cn(
                  'mt-1.5 w-full rounded-xl border bg-cream-100 p-4 text-[15px] leading-relaxed text-forest-900 outline-none focus:border-brand-500 focus:ring-4 focus:ring-brand-200/60',
                  tried && errors.message ? 'border-red-400' : 'border-transparent',
                )}
              />
              {tried && errors.message && <p className="mt-1 text-xs text-red-700">{errors.message}</p>}

              <div className="mt-4 flex items-center gap-3 rounded-2xl bg-brand-100 p-4">
                <Volume2 className="size-6 shrink-0 text-forest-700" />
                <div>
                  <p className="font-semibold text-forest-900">{t('alertForm.voiceTitle')}</p>
                  <p className="text-xs text-forest-600">{t('alertForm.voiceBody')}</p>
                </div>
              </div>
            </section>

            {/* 03 */}
            <section>
              <h2 className="text-xl font-semibold text-forest-900">
                <span className="mr-3">03</span>
                {t('alertForm.s3')}
              </h2>
              {verified.length === 0 ? (
                <p className="mt-3 text-sm text-forest-600">{t('alertForm.noVerified')}</p>
              ) : (
                <div className="mt-4 flex flex-wrap gap-2">
                  {verified.map((r) => {
                    const on = linked.includes(r.id)
                    return (
                      <button
                        key={r.id}
                        type="button"
                        onClick={() => toggleLinked(r.id)}
                        aria-pressed={on}
                        title={`${r.farmerName} · ${r.sector}`}
                        className={cn(
                          'inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition',
                          on ? 'bg-brand-600 text-white' : 'bg-brand-50 text-forest-700 ring-1 ring-brand-200 hover:ring-brand-400',
                        )}
                      >
                        #{r.id} · {r.sector}
                        {on && <Check className="size-3.5" />}
                      </button>
                    )
                  })}
                </div>
              )}
              {tried && errors.reports && <p className="mt-2 text-xs text-red-700">{errors.reports}</p>}
            </section>
          </fieldset>
        </Card>

        <div className="space-y-5">
          <div className="rounded-3xl bg-brand-100 p-5 sm:p-6">
            <h2 className="text-xl font-semibold text-forest-900">{t('alertForm.preview')}</h2>
            <p className="mt-1 text-xs text-forest-600">
              {sector} · {t('alertForm.previewHint')}
            </p>
            <div className="mt-4 rounded-2xl bg-harvest-100 p-5">
              <div className="flex items-start justify-between gap-3">
                <span className="rounded-lg bg-white px-2.5 py-1 text-xs font-semibold text-harvest-700">
                  {t(readOnly ? 'alertStatus.sent' : 'alertForm.awaiting')}
                </span>
                <CropIcon crop={crop} className="size-12" />
              </div>
              <p className="mt-3 break-words text-2xl font-bold text-harvest-700">{title || '—'}</p>
              <p className="mt-1 text-sm text-harvest-700">
                {sector} · {t('alertForm.within', { km: radiusKm })}
              </p>
              <p className="mt-4 whitespace-pre-line break-words text-[17px] leading-relaxed text-forest-900">{message}</p>
              <div className="mt-5 flex h-12 items-center gap-3 rounded-xl bg-brand-600 px-5 font-semibold text-white">
                <Volume2 className="size-5" />
                {t('farmer.home.openAlert')}
              </div>
            </div>
          </div>

          {!readOnly && (
            <Card>
              <h2 className="text-xl font-semibold text-forest-900">{t('alertForm.confirmFirst')}</h2>
              <div className="mt-4 space-y-3">
                {[0, 1].map((i) => (
                  <label key={i} className="flex cursor-pointer items-center gap-3 text-[15px] text-forest-900">
                    <input
                      type="checkbox"
                      checked={checks[i]}
                      onChange={(e) => setChecks((c) => c.map((v, j) => (j === i ? e.target.checked : v)))}
                      className="size-5 accent-brand-600"
                    />
                    {t(`alertForm.check${i + 1}`)}
                  </label>
                ))}
              </div>
              <Button onClick={send} disabled={!canSend} className="mt-6 h-14 w-full text-base">
                <Send className="size-5" />
                {t('alertForm.send')}
              </Button>
              {!canSend && <p className="mt-2 text-xs text-forest-600">{t(valid ? 'alertForm.tickBoth' : 'alertForm.completeForm')}</p>}
              <Button variant="ghost" onClick={saveDraft} className="mt-2 h-11 w-full">
                <Save className="size-4" />
                {t('alertForm.saveDraft')}
              </Button>
            </Card>
          )}
        </div>
      </div>

      <div className="mt-5 flex items-start gap-4 rounded-3xl bg-brand-100 p-5">
        <ShieldCheck className="size-6 shrink-0 text-forest-700" />
        <div>
          <p className="font-semibold text-forest-900">{t('alertForm.footerTitle')}</p>
          <p className="text-xs text-forest-600">{t('alertForm.footerBody')}</p>
        </div>
      </div>
    </div>
  )
}
