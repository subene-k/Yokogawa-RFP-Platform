import { Plus } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { ApiError } from '@/api/client'
import type { ProposalType } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { PageLoader } from '@/components/ui/Spinner'
import { InlineError } from '@/components/ui/States'
import { Switch } from '@/components/ui/Switch'
import { useToast } from '@/components/ui/Toast'
import { useProposalTypes, useSaveProposalType } from '@/pages/rfps/rfps.api'
import { useDomains } from './users.api'

const textarea =
  'block w-full rounded-md border border-border px-3 py-2 text-sm shadow-sm focus:border-brand focus:ring-2 focus:ring-brand/30 focus:outline-none'

/**
 * Proposal (report) types such as DES - Blending, DES - TMS and RSBM. Each belongs to a business domain. The AI
 * context is sent with every AI task for RFPs of that type. Types are deactivated, never deleted (RFPs keep them).
 */
export function ProposalTypesCard() {
  const types = useProposalTypes(true)
  const save = useSaveProposalType()
  const toast = useToast()
  const [editing, setEditing] = useState<ProposalType | 'new' | null>(null)

  async function toggle(t: ProposalType, isActive: boolean) {
    try {
      await save.mutateAsync({ id: t.id, patch: { isActive } })
      toast.success(`${t.name} ${isActive ? 'activated' : 'deactivated'}.`)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Could not save.')
    }
  }

  return (
    <Card>
      <CardHeader
        title="Proposal types"
        description="The kinds of proposal users choose when creating an RFP. The selected types decide which knowledge and AI context are used."
        actions={
          <Button size="sm" variant="secondary" icon={<Plus className="h-4 w-4" />} onClick={() => setEditing('new')}>
            Add type
          </Button>
        }
      />
      <CardBody className="divide-y divide-border p-0">
        {types.isPending && <PageLoader />}
        {types.data?.map((t) => (
          <div key={t.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
            <div className="min-w-0">
              <div className="flex items-center gap-2 text-sm font-medium text-ink">
                {t.name} <Badge>{t.domainCode}</Badge> <span className="font-mono text-xs text-muted">{t.code}</span>
                {!t.isActive && <Badge tone="warning">Inactive</Badge>}
              </div>
              {t.description && <div className="text-xs text-muted">{t.description}</div>}
            </div>
            <div className="flex items-center gap-3">
              <Button size="sm" variant="ghost" onClick={() => setEditing(t)}>
                Edit
              </Button>
              <Switch label={`${t.name} active`} checked={t.isActive} disabled={save.isPending} onCheckedChange={(v) => void toggle(t, v)} />
            </div>
          </div>
        ))}
      </CardBody>
      {editing && <ProposalTypeModal type={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
    </Card>
  )
}

function ProposalTypeModal({ type, onClose }: { type: ProposalType | null; onClose: () => void }) {
  const save = useSaveProposalType()
  const domains = useDomains()
  const toast = useToast()
  const [form, setForm] = useState({
    code: type?.code ?? '',
    domainCode: type?.domainCode ?? '',
    name: type?.name ?? '',
    description: type?.description ?? '',
    aiContext: type?.aiContext ?? '',
  })
  const [error, setError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const set = (k: keyof typeof form, v: string) => setForm((f) => ({ ...f, [k]: v }))

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    const errs: Record<string, string> = {}
    if (!form.name.trim()) errs.name = 'Name is required.'
    if (!type && !form.code.trim()) errs.code = 'Code is required.'
    if (!type && !form.domainCode) errs.domainCode = 'Choose a business domain.'
    setFieldErrors(errs)
    if (Object.keys(errs).length) return
    const common = { name: form.name.trim(), description: form.description || null, aiContext: form.aiContext || null }
    try {
      await save.mutateAsync(type ? { id: type.id, patch: common } : { create: { ...common, code: form.code.trim(), domainCode: form.domainCode, sortOrder: 100 } })
      toast.success('Proposal type saved.')
      onClose()
    } catch (err) {
      if (err instanceof ApiError) {
        setFieldErrors(err.fieldErrors())
        setError(err.message)
      } else setError('Could not save the proposal type.')
    }
  }

  return (
    <Modal
      open
      onOpenChange={(o) => !o && onClose()}
      size="lg"
      title={type ? `Edit ${type.name}` : 'Add proposal type'}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={save.isPending}>
            Cancel
          </Button>
          <Button type="submit" form="proposal-type" loading={save.isPending}>
            Save
          </Button>
        </>
      }
    >
      <form id="proposal-type" onSubmit={onSubmit} className="space-y-4" noValidate>
        <InlineError message={error} />
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Code" required error={fieldErrors.code} hint={type ? 'Cannot be changed.' : 'e.g. DES-SCM'}>
            {(id, d) => <Input id={id} aria-describedby={d} value={form.code} onChange={(e) => set('code', e.target.value)} disabled={!!type} maxLength={32} />}
          </Field>
          <Field label="Business domain" required error={fieldErrors.domainCode}>
            {(id, d) => (
              <Select id={id} aria-describedby={d} value={form.domainCode} onChange={(e) => set('domainCode', e.target.value)} disabled={!!type}>
                <option value="">Select…</option>
                {domains.data?.map((x) => (
                  <option key={x.id} value={x.code}>
                    {x.code}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Name" required error={fieldErrors.name}>
            {(id, d) => <Input id={id} aria-describedby={d} value={form.name} onChange={(e) => set('name', e.target.value)} maxLength={120} />}
          </Field>
        </div>
        <Field label="Description" error={fieldErrors.description}>
          {(id, d) => <Input id={id} aria-describedby={d} value={form.description} onChange={(e) => set('description', e.target.value)} maxLength={2000} />}
        </Field>
        <Field
          label="AI context"
          error={fieldErrors.aiContext}
          hint="Sent to the AI with every task for RFPs of this type: products, scope, vocabulary, typical proposal structure. No customer data."
        >
          {(id, d) => <textarea id={id} aria-describedby={d} rows={6} value={form.aiContext} onChange={(e) => set('aiContext', e.target.value)} maxLength={4000} className={textarea} />}
        </Field>
      </form>
    </Modal>
  )
}
