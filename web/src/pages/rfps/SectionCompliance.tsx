import { useQuery } from '@tanstack/react-query'
import { Download, Link2, Paperclip, RefreshCw, ShieldCheck, Trash2 } from 'lucide-react'
import { useState } from 'react'

import { apiFetch } from '@/api/client'
import type { LibraryItem, Page } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { ErrorState, errorMessage } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatBytes } from '@/lib/rfp'
import {
  AI_STATUS_LABEL,
  AI_STATUS_TONE,
  VERIFICATION_LABEL,
  evidenceDownloadUrl,
  useAssessSection,
  useEvidenceAction,
  useSectionCompliance,
  useSectionEvidence,
} from './compliance.api'
import { StatementModal, VerifyModal } from './ComplianceTab'

/** Evidence linked to one requirement: Content Library items or uploaded files (datasheets, certificates). */
export function EvidenceCard({ rfpId, sectionId }: { rfpId: string; sectionId: string }) {
  const toast = useToast()
  const ev = useSectionEvidence(sectionId)
  const act = useEvidenceAction(rfpId, sectionId)
  const [picking, setPicking] = useState(false)
  const [note, setNote] = useState('')
  if (ev.isPending) return <Card><CardBody><Spinner className="text-brand" /></CardBody></Card>
  if (ev.isError) return <Card><ErrorState error={ev.error} /></Card>
  const d = ev.data
  const run = (a: Parameters<typeof act.mutate>[0], ok: string) => act.mutate(a, { onSuccess: () => toast.success(ok), onError: (e) => toast.error(errorMessage(e)) })
  return (
    <Card>
      <CardHeader
        title="Evidence"
        description={d.required ? 'Evidence is required for this requirement.' : 'Optional supporting documents.'}
        actions={d.required && d.items.length === 0 ? <Badge tone="warning">Missing</Badge> : <Badge>{d.items.length}</Badge>}
      />
      <CardBody className="space-y-3">
        {d.items.length === 0 ? (
          <p className="text-sm text-muted">No evidence linked yet.</p>
        ) : (
          <ul className="space-y-2" aria-label="Evidence">
            {d.items.map((e) => (
              <li key={e.id} className="flex items-start justify-between gap-2 rounded-md border border-border px-3 py-2 text-sm">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {e.kind === 'library_item' ? <Link2 className="h-4 w-4 text-slate-500" aria-hidden /> : <Paperclip className="h-4 w-4 text-slate-500" aria-hidden />}
                    <span className="truncate font-medium">{e.name}</span>
                    {e.approval && <Badge tone={e.approval === 'approved' ? 'success' : 'warning'}>{e.approval === 'approved' ? 'Approved' : e.approval}</Badge>}
                    {e.unavailable && <Badge tone="danger">Unavailable</Badge>}
                  </div>
                  <div className="text-xs text-muted">
                    {e.kind === 'file' && e.sizeBytes ? `${formatBytes(e.sizeBytes)} · ` : ''}
                    {e.addedBy ? `added by ${e.addedBy.displayName}` : ''}
                    {e.note ? ` · ${e.note}` : ''}
                  </div>
                </div>
                <div className="flex shrink-0 gap-1">
                  {e.kind === 'file' && (
                    <a href={evidenceDownloadUrl(e.id)} className="inline-flex h-8 items-center rounded-md px-2 text-primary hover:bg-slate-100" aria-label={`Download ${e.name}`}>
                      <Download className="h-4 w-4" />
                    </a>
                  )}
                  {d.canEdit && (
                    <Button size="sm" variant="ghost" icon={<Trash2 className="h-4 w-4" />} aria-label={`Remove ${e.name}`} onClick={() => run({ kind: 'remove', evidenceId: e.id }, 'Evidence removed.')} />
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
        {d.canEdit && (
          <div className="space-y-2 border-t border-border pt-3">
            <Input aria-label="Evidence note" placeholder="Note (optional), e.g. revision or validity" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} />
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" variant="secondary" icon={<Link2 className="h-4 w-4" />} onClick={() => setPicking(true)}>Link library item</Button>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-border px-3 py-1.5 text-sm hover:bg-slate-50">
                <Paperclip className="h-4 w-4" /> Upload file
                <input type="file" className="sr-only" aria-label="Evidence file"
                  onChange={(e) => { const f = e.target.files?.[0]; if (f) { run({ kind: 'upload', file: f, note }, 'Evidence uploaded.'); setNote('') } e.target.value = '' }} />
              </label>
              <Select aria-label="Evidence required" className="h-8 w-48" value={d.requiredAuto ? 'auto' : d.required ? 'yes' : 'no'}
                onChange={(e) => run({ kind: 'required', required: e.target.value === 'auto' ? null : e.target.value === 'yes' }, 'Saved.')}>
                <option value="auto">Required: automatic</option>
                <option value="yes">Evidence required</option>
                <option value="no">Evidence not required</option>
              </Select>
            </div>
          </div>
        )}
      </CardBody>
      {picking && (
        <LibraryPicker onClose={() => setPicking(false)} onPick={(item) => { run({ kind: 'link', libraryItemId: item.id, note }, 'Library item linked.'); setNote(''); setPicking(false) }} />
      )}
    </Card>
  )
}

function LibraryPicker({ onClose, onPick }: { onClose: () => void; onPick: (item: LibraryItem) => void }) {
  const [q, setQ] = useState('')
  const items = useQuery({
    queryKey: ['library', 'picker', q],
    queryFn: ({ signal }) => apiFetch<Page<LibraryItem>>('/library/items', { signal, query: { q: q || undefined, pageSize: 20 } }),
  })
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title="Link a library item" description="Approved content of this RFP's business domains (and shared content) can be linked as evidence."
      footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      <div className="space-y-3">
        <Input aria-label="Search library items" placeholder="Search by name or folder" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
        {items.isPending ? <Spinner className="text-brand" /> : items.isError ? <ErrorState error={items.error} /> : (
          <ul className="max-h-80 space-y-1 overflow-auto" aria-label="Library items">
            {items.data.items.map((i) => (
              <li key={i.id} className="flex items-center justify-between gap-2 rounded-md px-2 py-1.5 hover:bg-slate-50">
                <div className="min-w-0 text-sm">
                  <div className="truncate font-medium">{i.name}</div>
                  <div className="truncate text-xs text-muted">{[i.domainCode, i.folder].filter(Boolean).join(' · ')}</div>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <Badge tone={i.approval === 'approved' ? 'success' : 'neutral'}>{i.approval}</Badge>
                  <Button size="sm" onClick={() => onPick(i)}>Link</Button>
                </div>
              </li>
            ))}
            {items.data.items.length === 0 && <li className="text-sm text-muted">No items found.</li>}
          </ul>
        )}
      </div>
    </Modal>
  )
}

/** The requirement's compliance: AI verdict, customer-facing statement and verification. */
export function SectionComplianceCard({ rfpId, sectionId }: { rfpId: string; sectionId: string }) {
  const toast = useToast()
  const data = useSectionCompliance(sectionId)
  const assess = useAssessSection(rfpId, sectionId)
  const [editing, setEditing] = useState(false)
  const [verifying, setVerifying] = useState(false)
  if (data.isPending) return <Card><CardBody><Spinner className="text-brand" /></CardBody></Card>
  if (data.isError) return null // not a requirement (instructions, headings): no compliance card
  const { row: r, vocabulary, aiEnabled, running } = data.data
  const v = r.verdict
  return (
    <Card>
      <CardHeader
        title="Compliance"
        description="AI assessment is advisory; the statement is verified by a reviewer."
        actions={r.skipped ? <Badge>Skipped</Badge> : undefined}
      />
      <CardBody className="space-y-3 text-sm">
        <div>
          <div className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">AI assessment</div>
          {running ? (
            <span className="flex items-center gap-2 text-muted"><Spinner size="sm" /> Assessing…</span>
          ) : v ? (
            <div className="space-y-1">
              <div className="flex flex-wrap gap-1">
                <Badge tone={AI_STATUS_TONE[v.aiStatus]}>{AI_STATUS_LABEL[v.aiStatus]}</Badge>
                <Badge tone={v.risk === 'high' ? 'danger' : v.risk === 'medium' ? 'warning' : 'neutral'}>{v.risk} risk</Badge>
                {v.stale && <Badge tone="warning">Stale — answer changed</Badge>}
                {v.downgraded && <Badge tone="info">No evidence</Badge>}
              </div>
              <p>{v.reason}</p>
              {v.suggestedFix && <p className="text-muted">Fix: {v.suggestedFix}</p>}
            </div>
          ) : (
            <span className="text-muted">Not assessed yet.</span>
          )}
          {r.capabilities.canAssess && aiEnabled && !r.skipped && (
            <Button size="sm" variant="secondary" className="mt-2" icon={<RefreshCw className="h-4 w-4" />} disabled={running} loading={assess.isPending}
              onClick={() => assess.mutate(undefined, { onError: (e) => toast.error(errorMessage(e)) })}>
              {v ? 'Re-assess' : 'Assess'}
            </Button>
          )}
        </div>
        <div className="border-t border-border pt-3">
          <div className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">Statement ({vocabulary.name})</div>
          {r.code ? (
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge tone="brand">{r.code}{r.codeLabel ? ` · ${r.codeLabel}` : ''}</Badge>
                <Badge tone={r.verification === 'verified' ? 'success' : r.verification === 'rejected' ? 'danger' : 'neutral'}>{VERIFICATION_LABEL[r.verification]}</Badge>
              </div>
              {r.remark && <p>{r.remark}</p>}
              {r.impact && <p className="text-muted">Impact: {r.impact}</p>}
              {r.changedSinceVerification && <p className="text-amber-700">The answer changed after verification.</p>}
              {r.verifiedBy && <p className="text-xs text-muted">{VERIFICATION_LABEL[r.verification]} by {r.verifiedBy.displayName}{r.verificationComment ? `: ${r.verificationComment}` : ''}</p>}
            </div>
          ) : (
            <p className="text-muted">No statement yet{v?.suggestedCode ? ` (AI suggests ${v.suggestedCode})` : ''}.</p>
          )}
          <div className="mt-2 flex flex-wrap gap-2">
            {r.capabilities.canEdit && !r.skipped && <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>{r.code ? 'Edit statement' : 'Set statement'}</Button>}
            {r.capabilities.canVerify && !r.skipped && <Button size="sm" icon={<ShieldCheck className="h-4 w-4" />} onClick={() => setVerifying(true)}>Verify</Button>}
          </div>
        </div>
      </CardBody>
      {editing && <StatementModal row={r} c={{ vocabulary }} rfpId={rfpId} onClose={() => setEditing(false)} />}
      {verifying && <VerifyModal row={r} rfpId={rfpId} onClose={() => setVerifying(false)} />}
    </Card>
  )
}
