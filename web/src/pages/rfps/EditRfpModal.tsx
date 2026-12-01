import { useState, type FormEvent } from 'react'

import { ApiError } from '@/api/client'
import { TENDER_TYPES, type RfpDetail, type RfpUpdate, type TenderType } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { InlineError } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { fromLocalInput, toLocalInput } from '@/lib/rfp'
import { useAssignableUsers, useUpdateRfp } from './rfps.api'

export function EditRfpModal({ rfp, open, onOpenChange }: { rfp: RfpDetail; open: boolean; onOpenChange: (o: boolean) => void }) {
  const toast = useToast()
  const update = useUpdateRfp(rfp.id)
  const users = useAssignableUsers(rfp.domain.code)
  const [form, setForm] = useState({
    title: rfp.title,
    customer: rfp.customer ?? '',
    vertical: rfp.vertical ?? '',
    referenceNumber: rfp.referenceNumber ?? '',
    tenderType: (rfp.tenderType ?? '') as TenderType | '',
    due: toLocalInput(rfp.dueAt),
    ownerId: rfp.owner.id,
    brief: rfp.brief ?? '',
  })
  const [error, setError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) => setForm((f) => ({ ...f, [k]: v }))

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    if (!form.title.trim()) {
      setFieldErrors({ title: 'Title is required.' })
      return
    }
    const patch: RfpUpdate = {}
    if (form.title.trim() !== rfp.title) patch.title = form.title.trim()
    if (form.customer !== (rfp.customer ?? '')) patch.customer = form.customer || null
    if (form.vertical !== (rfp.vertical ?? '')) patch.vertical = form.vertical || null
    if (form.referenceNumber !== (rfp.referenceNumber ?? '')) patch.referenceNumber = form.referenceNumber || null
    if (form.tenderType !== (rfp.tenderType ?? '')) patch.tenderType = form.tenderType || null
    if (form.brief !== (rfp.brief ?? '')) patch.brief = form.brief || null
    if (form.due !== toLocalInput(rfp.dueAt)) patch.dueAt = fromLocalInput(form.due)
    if (form.ownerId !== rfp.owner.id) patch.ownerId = form.ownerId
    if (!Object.keys(patch).length) {
      onOpenChange(false)
      return
    }
    try {
      await update.mutateAsync({ patch, version: rfp.version })
      toast.success('RFP updated.')
      onOpenChange(false)
    } catch (err) {
      if (err instanceof ApiError) {
        setFieldErrors(err.fieldErrors())
        setError(err.status === 412 ? 'Someone else changed this RFP. Close and reopen to see the latest version.' : err.message)
      } else setError('Could not save the RFP.')
    }
  }

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      size="lg"
      title="Edit RFP"
      description={`Business domain: ${rfp.domain.code} (cannot be changed after creation).`}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={update.isPending}>
            Cancel
          </Button>
          <Button type="submit" form="edit-rfp" loading={update.isPending}>
            Save changes
          </Button>
        </>
      }
    >
      <form id="edit-rfp" onSubmit={onSubmit} className="space-y-4" noValidate>
        <InlineError message={error} />
        <Field label="Title" required error={fieldErrors.title}>
          {(id, d) => <Input id={id} aria-describedby={d} value={form.title} onChange={(e) => set('title', e.target.value)} maxLength={300} />}
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Customer / issuer">{(id, d) => <Input id={id} aria-describedby={d} value={form.customer} onChange={(e) => set('customer', e.target.value)} />}</Field>
          <Field label="Vertical">{(id, d) => <Input id={id} aria-describedby={d} value={form.vertical} onChange={(e) => set('vertical', e.target.value)} />}</Field>
          <Field label="Reference number">{(id, d) => <Input id={id} aria-describedby={d} value={form.referenceNumber} onChange={(e) => set('referenceNumber', e.target.value)} />}</Field>
          <Field label="Tender type">
            {(id, d) => (
              <Select id={id} aria-describedby={d} value={form.tenderType} onChange={(e) => set('tenderType', e.target.value as TenderType | '')}>
                <option value="">Not specified</option>
                {TENDER_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Submission deadline">{(id, d) => <Input id={id} aria-describedby={d} type="datetime-local" value={form.due} onChange={(e) => set('due', e.target.value)} />}</Field>
          <Field label="Owner" error={fieldErrors.ownerId}>
            {(id, d) => (
              <Select id={id} aria-describedby={d} value={form.ownerId} onChange={(e) => set('ownerId', e.target.value)}>
                {!(users.data ?? []).some((u) => u.id === rfp.owner.id) && <option value={rfp.owner.id}>{rfp.owner.displayName}</option>}
                {(users.data ?? []).map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.displayName}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Field label="Brief">
          {(id, d) => (
            <textarea id={id} aria-describedby={d} rows={3} value={form.brief} onChange={(e) => set('brief', e.target.value)} className="block w-full rounded-md border border-border px-3 py-2 text-sm shadow-sm focus:border-brand focus:ring-2 focus:ring-brand/30 focus:outline-none" />
          )}
        </Field>
      </form>
    </Modal>
  )
}
