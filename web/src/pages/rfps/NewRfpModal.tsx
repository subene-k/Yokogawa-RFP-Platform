import { useNavigate } from '@tanstack/react-router'
import { guessMainFile } from '@/lib/mainFile'
import { useState, type FormEvent } from 'react'

import { ApiError } from '@/api/client'
import { TENDER_TYPES, type RfpCreate, type TenderType } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { FileDropzone } from '@/components/rfp/FileDropzone'
import { ProposalTypePicker } from '@/components/rfp/ProposalTypePicker'
import { Button } from '@/components/ui/Button'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { InlineError } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { fromLocalInput } from '@/lib/rfp'
import { useAssignableUsers, useCreateRfp, useProposalTypes } from './rfps.api'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/**
 * Emplay "New RFP" dialog, extended with the Yokogawa proposal types (DES - Blending, DES - TMS, RSBM; one or more),
 * reference, tender type, deadline and owner.
 */
export function NewRfpModal({ open, onOpenChange }: Props) {
  const { me } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const create = useCreateRfp()
  const domains = me?.domains ?? []

  const [title, setTitle] = useState('')
  const catalogue = useProposalTypes()
  const [types, setTypes] = useState<string[]>([])
  const [customer, setCustomer] = useState('')
  const [vertical, setVertical] = useState('')
  const [reference, setReference] = useState('')
  const [tenderType, setTenderType] = useState<TenderType | ''>('')
  const [due, setDue] = useState('')
  const [ownerId, setOwnerId] = useState('')
  const [brief, setBrief] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [mainIndex, setMainIndex] = useState(0)
  const [mainPicked, setMainPicked] = useState<File | null>(null) // the user's own choice, kept while that file stays
  const [error, setError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  // The RFP's domains follow from the selected types; the owner may come from any of them.
  const selectedDomains = [...new Set((catalogue.data ?? []).filter((t) => types.includes(t.code)).map((t) => t.domainCode))]
  const users = useAssignableUsers(selectedDomains)

  function onFilesChange(next: File[]) {
    setFiles(next)
    // Keep the file the user chose; otherwise suggest the most likely main document (same files, same answer).
    const kept = mainPicked ? next.indexOf(mainPicked) : -1
    if (kept >= 0) setMainIndex(kept)
    else {
      setMainPicked(null)
      setMainIndex(guessMainFile(next))
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setFieldErrors({})
    const errs: Record<string, string> = {}
    if (!title.trim()) errs.title = 'Title is required.'
    if (!types.length) errs.proposalTypes = 'Select at least one proposal type.'
    if (Object.keys(errs).length) {
      setFieldErrors(errs)
      return
    }
    const data: RfpCreate = {
      title: title.trim(),
      proposalTypes: types,
      customer: customer || null,
      vertical: vertical || null,
      referenceNumber: reference || null,
      tenderType: tenderType || null,
      brief: brief || null,
      dueAt: fromLocalInput(due),
      ownerId: ownerId || null,
      mainFileIndex: mainIndex,
    }
    try {
      const res = await create.mutateAsync({ data, files })
      if (res.rejectedFiles.length) {
        toast.error(`RFP created, but ${res.rejectedFiles.length} file(s) were rejected: ${res.rejectedFiles.map((r) => `${r.filename} (${r.reason})`).join('; ')}`)
      } else {
        toast.success('RFP created.')
      }
      onOpenChange(false)
      await navigate({ to: '/rfps/$rfpId', params: { rfpId: res.rfp.id } })
    } catch (err) {
      if (err instanceof ApiError) {
        setFieldErrors(err.fieldErrors())
        setError(err.message)
      } else setError('Could not create the RFP.')
    }
  }

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      size="lg"
      title="New RFP"
      description="Add the buyer's tender: the main document plus any other files that came with it (amendments, specifications, pricing sheets, emails). Requirements will be extracted from the main document."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={create.isPending}>
            Cancel
          </Button>
          <Button type="submit" form="new-rfp" loading={create.isPending}>
            {files.length ? 'Upload & create' : 'Create RFP'}
          </Button>
        </>
      }
    >
      <form id="new-rfp" onSubmit={onSubmit} className="space-y-4" noValidate>
        <InlineError message={error} />
        {domains.length === 0 && (
          <InlineError message="You are not assigned to a business domain. Ask an administrator to add you to RSBM or DES." />
        )}
        <Field label="Title" required error={fieldErrors.title}>
          {(id, d) => <Input id={id} aria-describedby={d} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} placeholder="e.g. Terminal Management System replacement" />}
        </Field>
        <ProposalTypePicker
          types={catalogue.data ?? []}
          value={types}
          onChange={(next) => {
            setTypes(next)
            setOwnerId('')
            setFieldErrors((errs) => ({ ...errs, proposalTypes: '' }))
          }}
          disabled={create.isPending}
          error={fieldErrors.proposalTypes}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Owner" hint="Defaults to you. Must belong to one of the RFP's business domains.">
            {(id, d) => (
              <Select id={id} aria-describedby={d} value={ownerId} onChange={(e) => setOwnerId(e.target.value)} disabled={!types.length || users.isPending}>
                <option value="">Me</option>
                {(users.data ?? []).filter((u) => u.id !== me?.id).map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.displayName}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Customer / issuer" error={fieldErrors.customer}>
            {(id, d) => <Input id={id} aria-describedby={d} value={customer} onChange={(e) => setCustomer(e.target.value)} maxLength={300} />}
          </Field>
          <Field label="Vertical" error={fieldErrors.vertical}>
            {(id, d) => <Input id={id} aria-describedby={d} value={vertical} onChange={(e) => setVertical(e.target.value)} maxLength={120} placeholder="e.g. Oil & Gas" />}
          </Field>
          <Field label="Reference number" error={fieldErrors.referenceNumber}>
            {(id, d) => <Input id={id} aria-describedby={d} value={reference} onChange={(e) => setReference(e.target.value)} maxLength={120} />}
          </Field>
          <Field label="Tender type">
            {(id, d) => (
              <Select id={id} aria-describedby={d} value={tenderType} onChange={(e) => setTenderType(e.target.value as TenderType | '')}>
                <option value="">Not specified</option>
                {TENDER_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Submission deadline" error={fieldErrors.dueAt}>
            {(id, d) => <Input id={id} aria-describedby={d} type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />}
          </Field>
        </div>
        <Field label="Brief (optional)" hint="Anything the team should know about this RFP." error={fieldErrors.brief}>
          {(id, d) => (
            <textarea
              id={id}
              aria-describedby={d}
              value={brief}
              onChange={(e) => setBrief(e.target.value)}
              maxLength={10000}
              rows={3}
              className="block w-full rounded-md border border-border px-3 py-2 text-sm shadow-sm focus:border-brand focus:ring-2 focus:ring-brand/30 focus:outline-none"
            />
          )}
        </Field>
        <fieldset className="space-y-2">
          <legend className="text-xs font-semibold tracking-wide text-slate-600 uppercase">Files</legend>
          <FileDropzone
            files={files}
            onChange={onFilesChange}
            disabled={create.isPending}
            hint="Main RFP document + supporting files. The main document is suggested from the file names (scope of work, specification); change it if needed. Executables and macro-enabled documents are rejected."
            renderExtra={(_f, i) => (
              <label className="flex shrink-0 items-center gap-1 text-xs text-muted">
                <input type="radio" name="main-file" checked={mainIndex === i} onChange={() => { setMainIndex(i); setMainPicked(files[i] ?? null) }} />
                Main document
              </label>
            )}
          />
        </fieldset>
      </form>
    </Modal>
  )
}
