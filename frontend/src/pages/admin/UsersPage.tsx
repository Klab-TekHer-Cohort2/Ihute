import { Search, UserPlus, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/Button'
import { Card, PageHeader, Pill } from '@/components/ui/Card'
import { Field, TextInput } from '@/components/ui/Field'
import { adminCreateErrorKey, createAdminOfficer, listAdminUsers, setAdminUserActive } from '@/lib/admin'
import { formatDate } from '@/lib/format'
import { cn } from '@/lib/utils'
import { isValidEmail, isValidRwPhone, MIN_PASSWORD_LENGTH } from '@/lib/validation'
import type { DirectoryUser, UserRole } from '@/types'

const ROLES: (UserRole | 'all')[] = ['all', 'farmer', 'officer', 'admin']
const EMPTY_OFFICER_FORM = { fullName: '', phone: '', email: '', password: '', district: '', sector: '' }
type OfficerFormField = keyof typeof EMPTY_OFFICER_FORM

export function UsersPage() {
  const { t } = useTranslation()
  const [users, setUsers] = useState<DirectoryUser[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(false)
  const [saveError, setSaveError] = useState(false)
  const [updatingId, setUpdatingId] = useState<string>()
  const [officerForm, setOfficerForm] = useState(EMPTY_OFFICER_FORM)
  const [formErrors, setFormErrors] = useState<Partial<Record<OfficerFormField, string>>>({})
  const [contactError, setContactError] = useState(false)
  const [createError, setCreateError] = useState<string>()
  const [createdName, setCreatedName] = useState<string>()
  const [creating, setCreating] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const createDialogRef = useRef<HTMLDialogElement>(null)
  const [role, setRole] = useState<(typeof ROLES)[number]>('all')
  const [q, setQ] = useState('')

  useEffect(() => {
    let cancelled = false
    listAdminUsers()
      .then((items) => {
        if (!cancelled) setUsers(items)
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
  }, [])

  useEffect(() => {
    const dialog = createDialogRef.current
    if (createOpen && dialog && !dialog.open) dialog.showModal()
  }, [createOpen])

  async function toggleUser(user: DirectoryUser) {
    setSaveError(false)
    setUpdatingId(user.id)
    try {
      await setAdminUserActive(user.id, !user.active)
      setUsers((current) => current.map((item) => item.id === user.id ? { ...item, active: !user.active } : item))
    } catch {
      setSaveError(true)
    } finally {
      setUpdatingId(undefined)
    }
  }

  async function submitOfficer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setCreateError(undefined)
    setCreatedName(undefined)

    const fullName = officerForm.fullName.trim()
    const phone = officerForm.phone.trim()
    const email = officerForm.email.trim()
    const district = officerForm.district.trim()
    const sector = officerForm.sector.trim()
    const nextErrors: Partial<Record<OfficerFormField, string>> = {}
    const missingContact = !phone && !email

    if (fullName.length < 2 || fullName.length > 120) nextErrors.fullName = t('admin.users.createErrors.name')
    if (phone && !isValidRwPhone(phone)) nextErrors.phone = t('admin.users.createErrors.phone')
    if (email && !isValidEmail(email)) nextErrors.email = t('admin.users.createErrors.email')
    if (officerForm.password.length < MIN_PASSWORD_LENGTH || officerForm.password.length > 64) {
      nextErrors.password = t('admin.users.createErrors.password')
    }
    if (!district || district.length > 80) nextErrors.district = t('admin.users.createErrors.district')
    if (sector.length > 80) nextErrors.sector = t('admin.users.createErrors.sector')

    setFormErrors(nextErrors)
    setContactError(missingContact)
    if (missingContact || Object.keys(nextErrors).length > 0) return

    setCreating(true)
    try {
      const created = await createAdminOfficer({
        fullName,
        phone: phone || undefined,
        email: email || undefined,
        password: officerForm.password,
        district,
        sector: sector || undefined,
      })
      setUsers((current) => [created, ...current])
      setOfficerForm(EMPTY_OFFICER_FORM)
      setRole('officer')
      setQ('')
      setCreatedName(created.fullName)
      setCreateOpen(false)
    } catch (error) {
      setCreateError(adminCreateErrorKey(error))
    } finally {
      setCreating(false)
    }
  }

  const rows = useMemo(() => {
    const s = q.trim().toLowerCase()
    return users.filter(
      (u) => (role === 'all' || u.role === role) && (!s || [u.fullName, u.phone, u.email ?? '', u.sector, u.district].some((v) => v.toLowerCase().includes(s))),
    )
  }, [users, role, q])

  return (
    <div>
      <PageHeader
        title={t('admin.users.title')}
        subtitle={t('admin.users.subtitle')}
        aside={
          <Button
            type="button"
            aria-haspopup="dialog"
            aria-expanded={createOpen}
            onClick={() => {
              setCreateError(undefined)
              setCreateOpen(true)
            }}
          >
            <UserPlus className="size-4" />
            {t('admin.users.addNew')}
          </Button>
        }
      />
      {loadError && <p role="alert" className="mb-4 rounded-xl bg-red-50 p-4 text-sm text-red-800">{t('admin.loadError')}</p>}
      {saveError && <p role="alert" className="mb-4 rounded-xl bg-red-50 p-4 text-sm text-red-800">{t('admin.saveError')}</p>}
      {createdName && <p role="status" className="mb-4 rounded-xl bg-brand-50 p-3 text-sm text-forest-800">{t('admin.users.created', { name: createdName })}</p>}
      {createOpen && (
        <dialog
          ref={createDialogRef}
          aria-labelledby="create-officer-title"
          onCancel={(event) => {
            event.preventDefault()
            if (!creating) setCreateOpen(false)
          }}
          onClick={(event) => {
            if (event.target === event.currentTarget && !creating) setCreateOpen(false)
          }}
          className="m-auto max-h-[90vh] w-[calc(100%-2rem)] max-w-3xl overflow-y-auto rounded-3xl border-0 bg-transparent p-0 shadow-2xl backdrop:bg-forest-950/60"
        >
          <Card className="relative m-0">
            <div className="mb-4 flex items-start justify-between gap-4">
              <div>
                <h2 id="create-officer-title" className="text-xl font-semibold text-forest-900">{t('admin.users.createTitle')}</h2>
                <p className="mt-1 text-sm text-forest-600">{t('admin.users.createHint')}</p>
              </div>
              <button
                type="button"
                aria-label={t('admin.users.close')}
                disabled={creating}
                onClick={() => setCreateOpen(false)}
                className="grid size-9 shrink-0 place-items-center rounded-xl text-forest-600 hover:bg-cream-100 disabled:opacity-50"
              >
                <X className="size-5" />
              </button>
            </div>
            {createError && <p role="alert" className="mb-4 rounded-xl bg-red-50 p-3 text-sm text-red-800">{t(createError)}</p>}
            <form onSubmit={(event) => void submitOfficer(event)} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label={t('admin.users.fields.name')} error={formErrors.fullName}>
                  {({ id, describedBy, invalid }) => (
                    <TextInput id={id} aria-describedby={describedBy} invalid={invalid} autoComplete="name" autoFocus value={officerForm.fullName}
                      onChange={(event) => setOfficerForm((current) => ({ ...current, fullName: event.target.value }))} />
                  )}
                </Field>
                <Field label={t('admin.users.fields.phone')} error={formErrors.phone}>
                  {({ id, describedBy, invalid }) => (
                    <TextInput id={id} aria-describedby={describedBy} invalid={invalid} type="tel" autoComplete="tel" value={officerForm.phone}
                      onChange={(event) => setOfficerForm((current) => ({ ...current, phone: event.target.value }))} />
                  )}
                </Field>
                <Field label={t('admin.users.fields.email')} error={formErrors.email}>
                  {({ id, describedBy, invalid }) => (
                    <TextInput id={id} aria-describedby={describedBy} invalid={invalid} type="email" autoComplete="email" value={officerForm.email}
                      onChange={(event) => setOfficerForm((current) => ({ ...current, email: event.target.value }))} />
                  )}
                </Field>
                <Field label={t('admin.users.fields.password')} error={formErrors.password}>
                  {({ id, describedBy, invalid }) => (
                    <TextInput id={id} aria-describedby={describedBy} invalid={invalid} type="password" autoComplete="new-password" value={officerForm.password}
                      onChange={(event) => setOfficerForm((current) => ({ ...current, password: event.target.value }))} />
                  )}
                </Field>
                <Field label={t('admin.users.fields.district')} error={formErrors.district}>
                  {({ id, describedBy, invalid }) => (
                    <TextInput id={id} aria-describedby={describedBy} invalid={invalid} value={officerForm.district}
                      onChange={(event) => setOfficerForm((current) => ({ ...current, district: event.target.value }))} />
                  )}
                </Field>
                <Field label={t('admin.users.fields.sector')} error={formErrors.sector}>
                  {({ id, describedBy, invalid }) => (
                    <TextInput id={id} aria-describedby={describedBy} invalid={invalid} value={officerForm.sector}
                      onChange={(event) => setOfficerForm((current) => ({ ...current, sector: event.target.value }))} />
                  )}
                </Field>
              </div>
              {contactError && <p role="alert" className="text-sm text-red-700">{t('admin.users.createErrors.contact')}</p>}
              <div className="flex justify-end gap-3 pt-1">
                <Button type="button" variant="secondary" disabled={creating} onClick={() => setCreateOpen(false)}>
                  {t('admin.users.cancel')}
                </Button>
                <Button type="submit" disabled={creating}>
                  {creating ? t('admin.users.creating') : t('admin.users.createButton')}
                </Button>
              </div>
            </form>
          </Card>
        </dialog>
      )}
      <Card>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex gap-2 overflow-x-auto">
            {ROLES.map((r) => (
              <button
                key={r}
                onClick={() => setRole(r)}
                aria-pressed={role === r}
                className={cn(
                  'shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition',
                  role === r ? 'bg-forest-900 text-white' : 'bg-cream-100 text-forest-700 hover:bg-cream-200',
                )}
              >
                {r === 'all' ? t('admin.users.all') : t(`roles.${r}`)}
              </button>
            ))}
          </div>
          <div className="relative sm:w-64">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-forest-600" />
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={t('officer.table.search')}
              aria-label={t('officer.table.search')}
              className="h-11 w-full rounded-xl border border-brand-200 bg-cream-50 pl-10 pr-3 text-sm outline-none focus:border-brand-500 focus:ring-4 focus:ring-brand-200/60"
            />
          </div>
        </div>

        <div className="mt-5 overflow-x-auto">
          {loading ? (
            <p role="status" className="p-8 text-center text-sm text-forest-600">{t('common.loading')}</p>
          ) : !loadError ? (
            <table className="w-full min-w-[640px] text-sm">
              <thead>
                <tr className="text-left text-[11px] font-semibold uppercase tracking-wide text-forest-600">
                  {['name', 'role', 'phone', 'location', 'joined', 'status'].map((h) => (
                    <th key={h} className="border-b border-cream-200 px-3 py-3">
                      {t(`admin.users.cols.${h}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-cream-200">
                {rows.map((u) => (
                  <tr key={u.id} className="text-forest-900">
                    <td className="px-3 py-3 font-semibold">{u.fullName}</td>
                    <td className="px-3 py-3">{t(`roles.${u.role}`)}</td>
                    <td className="px-3 py-3 tabular-nums">{u.phone || u.email || '—'}</td>
                    <td className="px-3 py-3">
                      {u.sector}, {u.district}
                    </td>
                    <td className="px-3 py-3 text-forest-600">{formatDate(u.joinedAt)}</td>
                    <td className="px-3 py-3">
                      <button
                        onClick={() => void toggleUser(u)}
                        title={t('admin.users.toggle')}
                        disabled={updatingId === u.id}
                        className="rounded-lg disabled:cursor-wait disabled:opacity-60"
                      >
                        <Pill tone={u.active ? 'green' : 'gray'}>{t(u.active ? 'admin.users.active' : 'admin.users.inactive')}</Pill>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
          {!loading && !loadError && rows.length === 0 && <p className="p-8 text-center text-sm text-forest-600">{t('officer.table.empty')}</p>}
        </div>
      </Card>
    </div>
  )
}
