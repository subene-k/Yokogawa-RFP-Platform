import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { useState, type FormEvent, type KeyboardEvent } from 'react'

import { ApiError, apiFetch } from '@/api/client'
import type { TenantSettings, TenantSettingsUpdate } from '@/api/types'
import { ME_KEY } from '@/auth/AuthProvider'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader, PageHeader } from '@/components/ui/Card'
import { Field, Input } from '@/components/ui/Field'
import { PageLoader } from '@/components/ui/Spinner'
import { ErrorState, InlineError } from '@/components/ui/States'
import { Switch } from '@/components/ui/Switch'
import { useToast } from '@/components/ui/Toast'
import { ComplianceVocabulariesCard } from './ComplianceVocabulariesCard'
import { DomainGuidelinesCard } from './LibrarySettingsCards'
import { ProposalTypesCard } from './ProposalTypesCard'

const KEY = ['settings', 'tenant'] as const
const FEATURES: { key: string; label: string; description: string }[] = [
  { key: 'tenderDiscovery', label: 'Tender discovery', description: 'Opportunity Finder and Tender Sources (planned for a later phase).' },
  { key: 'dealReview', label: 'Deal review', description: 'Bid / no-bid scorecard on the Summary tab of each RFP, scored against the RFP Eval Instructions of its domain.' },
  { key: 'anomalyCheck', label: 'Anomaly check', description: 'Find contradictions across tender files (planned for a later phase).' },
]

export function TenantSettingsPage() {
  const q = useQuery({ queryKey: KEY, queryFn: () => apiFetch<TenantSettings>('/settings/tenant') })
  if (q.isPending) return <PageLoader />
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />
  return <TenantSettingsForm key={q.data.version} initial={q.data} />
}

function TenantSettingsForm({ initial }: { initial: TenantSettings }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [form, setForm] = useState<TenantSettings>(initial)
  const [domainInput, setDomainInput] = useState('')
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)

  const save = useMutation({
    mutationFn: (body: TenantSettingsUpdate) => apiFetch<TenantSettings>('/settings/tenant', { method: 'PATCH', body, ifMatch: initial.version }),
    onSuccess: (data) => {
      qc.setQueryData(KEY, data)
      void qc.invalidateQueries({ queryKey: ME_KEY })
      toast.success('Tenant settings saved.')
    },
  })

  const set = <K extends keyof TenantSettings>(k: K, v: TenantSettings[K]) => setForm((f) => ({ ...f, [k]: v }))
  const dirty = JSON.stringify(form) !== JSON.stringify(initial)

  function addDomain() {
    const d = domainInput.trim().toLowerCase()
    if (d && !form.signupDomains.includes(d)) set('signupDomains', [...form.signupDomains, d])
    setDomainInput('')
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setFieldErrors({})
    const body: TenantSettingsUpdate = {
      brandName: form.brandName,
      respondingCompany: form.respondingCompany,
      accentColor: form.accentColor,
      sidebarColor: form.sidebarColor,
      senderName: form.senderName || null,
      senderAddress: form.senderAddress || null,
      supportEmail: form.supportEmail || null,
      signupDomains: form.signupDomains,
      inviteOnly: form.inviteOnly,
      notificationsEnabled: form.notificationsEnabled,
      featureFlags: Object.fromEntries(FEATURES.map((f) => [f.key, !!form.featureFlags[f.key]])),
    }
    try {
      await save.mutateAsync(body)
    } catch (err) {
      if (err instanceof ApiError) {
        setFieldErrors(err.fieldErrors())
        setError(err.status === 412 ? 'Someone else changed these settings. Reload the page to see the latest values.' : err.message)
      } else setError('Could not save settings.')
    }
  }

  const color = (k: 'accentColor' | 'sidebarColor', label: string, hint: string) => (
    <Field label={label} hint={hint} error={fieldErrors[k]}>
      {(id, d) => (
        <div className="flex items-center gap-2">
          <input type="color" aria-label={`${label} picker`} value={form[k]} onChange={(e) => set(k, e.target.value.toUpperCase())} className="h-10 w-12 cursor-pointer rounded border border-border" />
          <Input id={id} aria-describedby={d} value={form[k]} onChange={(e) => set(k, e.target.value)} className="w-32 font-mono" maxLength={7} />
        </div>
      )}
    </Field>
  )

  return (
    <>
    <form onSubmit={onSubmit} noValidate>
      <PageHeader
        title="Tenant Settings"
        description="Branding, email identity, sign-up rules and feature switches for this workspace. Changes are audited."
        actions={
          <Button type="submit" loading={save.isPending} disabled={!dirty}>
            Save changes
          </Button>
        }
      />
      <div className="space-y-6">
        <InlineError message={error} />

        <Card>
          <CardHeader title="Brand & identity" />
          <CardBody className="grid gap-5 md:grid-cols-2">
            <Field label="Brand name" required hint="Shown in the sidebar, sign-in page and email subjects." error={fieldErrors.brandName}>
              {(id, d) => <Input id={id} aria-describedby={d} value={form.brandName} onChange={(e) => set('brandName', e.target.value)} maxLength={100} />}
            </Field>
            <Field label="Responding company" hint="The company the AI writes proposals on behalf of." error={fieldErrors.respondingCompany}>
              {(id, d) => <Input id={id} aria-describedby={d} value={form.respondingCompany} onChange={(e) => set('respondingCompany', e.target.value)} maxLength={200} />}
            </Field>
            {color('accentColor', 'Accent colour', 'Active navigation item and focus ring.')}
            {color('sidebarColor', 'Sidebar colour', 'Must be dark: navigation text stays white.')}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Email & links" description="Notification e-mails (assignments, review requests, approvals, comments) use these sender details. In-app notifications are always on." />
          <CardBody className="grid gap-5 md:grid-cols-3">
            <Field label="Sender display name" error={fieldErrors.senderName}>
              {(id, d) => <Input id={id} aria-describedby={d} value={form.senderName ?? ''} onChange={(e) => set('senderName', e.target.value)} />}
            </Field>
            <Field label="Sender address" error={fieldErrors.senderAddress}>
              {(id, d) => <Input id={id} aria-describedby={d} type="email" value={form.senderAddress ?? ''} onChange={(e) => set('senderAddress', e.target.value)} />}
            </Field>
            <Field label="Support inbox" error={fieldErrors.supportEmail}>
              {(id, d) => <Input id={id} aria-describedby={d} type="email" value={form.supportEmail ?? ''} onChange={(e) => set('supportEmail', e.target.value)} />}
            </Field>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Access & sign-up" />
          <CardBody className="space-y-5">
            <Field label="Allowed sign-in domains" hint="Informational for SSO provisioning. Users must still be added in Manage Users." error={fieldErrors.signupDomains}>
              {(id, d) => (
                <div className="space-y-2">
                  <div className="flex flex-wrap gap-2">
                    {form.signupDomains.map((dm) => (
                      <span key={dm} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 text-sm">
                        {dm}
                        <button type="button" aria-label={`Remove ${dm}`} onClick={() => set('signupDomains', form.signupDomains.filter((x) => x !== dm))}>
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </span>
                    ))}
                  </div>
                  <div className="flex gap-2">
                    <Input
                      id={id}
                      aria-describedby={d}
                      placeholder="example.com"
                      value={domainInput}
                      onChange={(e) => setDomainInput(e.target.value)}
                      onKeyDown={(e: KeyboardEvent) => {
                        if (e.key === 'Enter') {
                          e.preventDefault()
                          addDomain()
                        }
                      }}
                      className="max-w-xs"
                    />
                    <Button variant="secondary" onClick={addDomain} disabled={!domainInput.trim()}>
                      Add
                    </Button>
                  </div>
                </div>
              )}
            </Field>
            <Switch showLabel label="Invite-only access" checked={form.inviteOnly} onCheckedChange={(v) => set('inviteOnly', v)} />
            <Switch showLabel label="Send notification emails" checked={form.notificationsEnabled} onCheckedChange={(v) => set('notificationsEnabled', v)} />
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Features" description="Optional modules. Turning a feature off never deletes data." />
          <CardBody className="space-y-4">
            {FEATURES.map((f) => (
              <div key={f.key} className="flex items-start justify-between gap-4">
                <div>
                  <div className="text-sm font-medium text-ink">{f.label}</div>
                  <div className="text-xs text-muted">{f.description}</div>
                </div>
                <Switch label={f.label} checked={!!form.featureFlags[f.key]} onCheckedChange={(v) => set('featureFlags', { ...form.featureFlags, [f.key]: v })} />
              </div>
            ))}
          </CardBody>
        </Card>
      </div>
    </form>
    <div className="mt-6">
      <ProposalTypesCard />
      <DomainGuidelinesCard />
      <ComplianceVocabulariesCard />
    </div>
    </>
  )
}
