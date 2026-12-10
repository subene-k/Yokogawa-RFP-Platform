import { AlertTriangle, CheckCircle2, FileDown, ImageUp, ListTree, RefreshCw, Tags, Users } from 'lucide-react'
import { useState } from 'react'

import { ApiError } from '@/api/client'
import type { OutlineClause, OutlineEntry, ProposalOutline, RfpDetail } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState, InlineError, errorMessage } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { API_BASE } from '@/api/client'
import {
  useApplyOwners,
  useArchitectureAction,
  useArchitectureCandidates,
  useOutline,
  useOutlineExport,
  usePatchOutline,
  useStartTagging,
} from './outline.api'

export const ROLE_LABEL: Record<string, string> = {
  proposal_manager: 'Proposal manager',
  solution_engineer: 'Solution engineer',
  project_manager: 'Project manager',
  resource_manager: 'Resource manager',
  service_manager: 'Service manager',
  commercial: 'Commercial',
  legal: 'Legal',
}

/** RFP → Proposal outline (Phase 12): the master proposal TOC applied to this tender — tender rules, sections
 * included or excluded with their reason and owner, requirements held for review, architecture, and the two exports. */
export function OutlineTab({ rfp }: { rfp: RfpDetail }) {
  const outline = useOutline(rfp.id)
  if (outline.isPending) return <Spinner className="text-brand" />
  if (outline.isError) return <ErrorState error={outline.error} onRetry={() => void outline.refetch()} />
  if (outline.data === null)
    return (
      <Card>
        <EmptyState
          icon={<ListTree className="h-10 w-10" aria-hidden />}
          title="No master proposal structure for this RFP"
          description="The proposal outline is available for proposal types with a master TOC (DES-TMS). Select DES-TMS on the RFP to use it."
        />
      </Card>
    )
  const o = outline.data
  return (
    <div className="space-y-6">
      <div className="grid gap-6 xl:grid-cols-2">
        <RulesCard rfp={rfp} o={o} />
        <ExportCard rfp={rfp} />
      </div>
      <TaggingCard rfp={rfp} o={o} />
      <SectionsCard rfp={rfp} o={o} />
      <HeldCard o={o} />
      <ArchitectureCard rfp={rfp} o={o} />
    </div>
  )
}

function RulesCard({ rfp, o }: { rfp: RfpDetail; o: ProposalOutline }) {
  const patch = usePatchOutline(rfp.id)
  const toast = useToast()
  const r = o.rules
  const [dev, setDev] = useState<string>(r.deviationsAllowed === null ? '' : String(r.deviationsAllowed))
  const [ass, setAss] = useState<string>(r.assumptionsAllowed === null ? '' : String(r.assumptionsAllowed))
  const [sep, setSep] = useState(r.separateCommercial)
  const [buyer, setBuyer] = useState(r.buyerStructure)
  const tri = (v: string) => (v === '' ? null : v === 'true')
  const save = (confirmed: boolean) =>
    patch.mutate(
      {
        version: o.version,
        rules: { deviationsAllowed: tri(dev), assumptionsAllowed: tri(ass), separateCommercial: sep, buyerStructure: buyer, confirmed },
      },
      { onSuccess: () => toast.success(confirmed ? 'Tender rules confirmed.' : 'Tender rules saved.'), onError: (e) => toast.error(errorMessage(e)) },
    )
  return (
    <Card>
      <CardHeader
        title="Tender rules"
        description="Read from the tender; confirm them before the customer export. They decide sections such as 2.9 and the deviation list."
        actions={r.confirmed ? <Badge tone="success">Confirmed</Badge> : <Badge tone="warning">Not confirmed</Badge>}
      />
      <CardBody className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Deviations allowed?">
            {(id) => (
              <Select id={id} value={dev} onChange={(e) => setDev(e.target.value)} disabled={!o.canEdit}>
                <option value="">Not stated</option>
                <option value="true">Yes</option>
                <option value="false">No (deviation list must be empty)</option>
              </Select>
            )}
          </Field>
          <Field label="Assumptions allowed?">
            {(id) => (
              <Select id={id} value={ass} onChange={(e) => setAss(e.target.value)} disabled={!o.canEdit}>
                <option value="">Not stated</option>
                <option value="true">Yes</option>
                <option value="false">No (section 2.9 is removed)</option>
              </Select>
            )}
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={sep} disabled={!o.canEdit} onChange={(e) => setSep(e.target.checked)} /> Commercial proposal is a separate volume</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={buyer} disabled={!o.canEdit} onChange={(e) => setBuyer(e.target.checked)} /> The tender prescribes its own proposal structure (adds a cross-reference table)</label>
        {r.hints.length > 0 && (
          <div className="rounded-md bg-slate-50 p-3 text-sm">
            <p className="mb-1 font-medium">Found in the tender</p>
            <ul className="space-y-1">
              {r.hints.map((h) => (
                <li key={`${h.rule}-${h.sectionId}`}>
                  <span className="font-mono text-xs">{h.clause}</span> — {h.rule.replace(/_/g, ' ')}: <span className="text-muted">“{h.quote}”</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {o.canEdit && (
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" loading={patch.isPending} onClick={() => save(false)}>Save</Button>
            <Button size="sm" icon={<CheckCircle2 className="h-4 w-4" />} loading={patch.isPending} onClick={() => save(true)}>Confirm rules</Button>
          </div>
        )}
      </CardBody>
    </Card>
  )
}

function TaggingCard({ rfp, o }: { rfp: RfpDetail; o: ProposalOutline }) {
  const tag = useStartTagging(rfp.id)
  const owners = useApplyOwners(rfp.id)
  const patch = usePatchOutline(rfp.id)
  const toast = useToast()
  const t = o.tagging
  const members = rfp.members.map((m) => m.user)
  return (
    <Card>
      <CardHeader
        title="Master codes and owners"
        description={`Each tender clause carries a ${o.catalogName} code; the code decides the proposal section that answers it.`}
        actions={
          o.canEdit && (
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" icon={<Tags className="h-4 w-4" />} loading={tag.isPending}
                onClick={() => tag.mutate(t.untagged > 0, { onSuccess: () => toast.success('Tagging started. Codes appear as each batch finishes.'), onError: (e) => toast.error(errorMessage(e)) })}>
                {t.untagged > 0 ? `Tag ${t.untagged} untagged` : 'Re-tag (AI)'}
              </Button>
              <Button size="sm" variant="secondary" icon={<Users className="h-4 w-4" />} loading={owners.isPending}
                onClick={() => owners.mutate(undefined, { onSuccess: (r) => toast.success(`${r.assigned} requirement(s) assigned, ${r.skipped} already had an owner.`), onError: (e) => toast.error(errorMessage(e)) })}>
                Apply section owners
              </Button>
            </div>
          )
        }
      />
      <CardBody className="space-y-4">
        <div className="flex flex-wrap gap-2 text-sm">
          <Badge tone="info">{t.leaves} clauses</Badge>
          <Badge tone="success">{t.tagged} tagged</Badge>
          <Badge tone={t.untagged ? 'warning' : 'neutral'}>{t.untagged} untagged</Badge>
          <Badge tone={t.unmapped ? 'warning' : 'neutral'}>{t.unmapped} unmapped</Badge>
          <Badge tone="neutral">{t.reviewed} reviewed by a person</Badge>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {Object.entries(ROLE_LABEL).map(([role, label]) => (
            <Field key={role} label={label}>
              {(id) => (
                <Select id={id} value={o.roleOwners[role] ?? ''} disabled={!o.canEdit || patch.isPending}
                  onChange={(e) => patch.mutate({ version: o.version, roleOwners: { ...o.roleOwners, [role]: e.target.value } }, { onError: (er) => toast.error(errorMessage(er)) })}>
                  <option value="">Unassigned</option>
                  {members.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
                </Select>
              )}
            </Field>
          ))}
        </div>
      </CardBody>
    </Card>
  )
}

function SectionsCard({ rfp, o }: { rfp: RfpDetail; o: ProposalOutline }) {
  const [editing, setEditing] = useState<OutlineEntry | null>(null)
  return (
    <Card>
      <CardHeader title="Proposal sections" description="Core sections are always in; conditional ones only when the tender triggers them. Change a decision with a reason." />
      <CardBody className="overflow-x-auto p-0">
        <table className="w-full text-sm" aria-label="Proposal sections">
          <thead className="bg-slate-50 text-left text-xs uppercase text-muted">
            <tr><th className="px-4 py-2">Section</th><th className="px-4 py-2">Status</th><th className="px-4 py-2">Why</th><th className="px-4 py-2">Owner</th><th className="px-4 py-2 text-right">Clauses</th><th className="px-4 py-2" /></tr>
          </thead>
          <tbody>
            {o.entries.map((e) => (
              <tr key={e.key} className={e.included ? 'border-t border-border' : 'border-t border-border text-muted'} data-testid={`outline-${e.key}`}>
                <td className="px-4 py-2" style={{ paddingLeft: `${1 + (e.level - 1) * 1.25}rem` }}>
                  <span className="font-mono text-xs">{e.included ? e.number : e.key}</span> {e.title}
                  {e.variant && <Badge tone="brand" className="ml-2">Mode {e.variant}</Badge>}
                  {e.volume === 'commercial' && <Badge tone="neutral" className="ml-2">Separate volume</Badge>}
                </td>
                <td className="px-4 py-2">{e.included ? <Badge tone="success">Included</Badge> : <Badge tone="neutral">Excluded</Badge>}{e.overridden && <Badge tone="warning" className="ml-1">Changed</Badge>}</td>
                <td className="px-4 py-2 text-xs">{e.reason}{e.triggerClauses.length > 0 && <span className="text-muted"> (clauses {e.triggerClauses.slice(0, 4).join(', ')})</span>}</td>
                <td className="px-4 py-2 text-xs">{e.ownerName ?? e.ownerRoles.map((r) => ROLE_LABEL[r] ?? r).join(', ')}</td>
                <td className="px-4 py-2 text-right">{e.requirementCount}</td>
                <td className="px-4 py-2 text-right">{o.canEdit && e.kind !== 'buyer' && <Button size="sm" variant="ghost" onClick={() => setEditing(e)}>{e.included ? 'Exclude' : 'Include'}</Button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardBody>
      {editing && <OverrideModal rfp={rfp} o={o} entry={editing} onClose={() => setEditing(null)} />}
    </Card>
  )
}

function OverrideModal({ rfp, o, entry, onClose }: { rfp: RfpDetail; o: ProposalOutline; entry: OutlineEntry; onClose: () => void }) {
  const patch = usePatchOutline(rfp.id)
  const [reason, setReason] = useState('')
  const toast = useToast()
  const include = !entry.included
  return (
    <Modal open onOpenChange={(v) => !v && onClose()} title={`${include ? 'Include' : 'Exclude'} ${entry.key} ${entry.title}`} description="The reason is shown in the internal draft and kept in the audit log."
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button disabled={reason.trim().length < 5} loading={patch.isPending}
          onClick={() => patch.mutate({ version: o.version, sections: [{ key: entry.key, include, reason: reason.trim() }] }, { onSuccess: () => { toast.success('Outline updated.'); onClose() }, onError: (e) => toast.error(errorMessage(e)) })}>
          {include ? 'Include' : 'Exclude'}
        </Button>
      </>}>
      <Field label="Reason" required>{(id) => <Input id={id} value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} />}</Field>
      <InlineError message={patch.error ? errorMessage(patch.error) : null} />
    </Modal>
  )
}

function ClauseList({ items, empty }: { items: OutlineClause[]; empty: string }) {
  if (items.length === 0) return <p className="text-sm text-muted">{empty}</p>
  return (
    <ul className="divide-y divide-border text-sm">
      {items.map((c) => (
        <li key={c.id} className="py-1.5"><span className="font-mono text-xs">{c.clause}</span> {c.name} <Badge tone="neutral" className="ml-1">{c.code}</Badge>{c.reason && <span className="text-xs text-muted"> — {c.reason}</span>}</li>
      ))}
    </ul>
  )
}

function HeldCard({ o }: { o: ProposalOutline }) {
  return (
    <Card>
      <CardHeader title="Held for review" description="Requirements the platform did not place: give them a code on the Requirements tab, include their section, or raise a query. They are never forced into the nearest section." />
      <CardBody className="grid gap-6 lg:grid-cols-3">
        <div><h3 className="mb-2 text-sm font-semibold">Unmapped ({o.unmapped.length})</h3><ClauseList items={o.unmapped} empty="None." /></div>
        <div><h3 className="mb-2 text-sm font-semibold">Section excluded ({o.unplaced.length})</h3><ClauseList items={o.unplaced} empty="None." /></div>
        <div><h3 className="mb-2 text-sm font-semibold">Out of pilot scope ({o.outOfScope.length})</h3><ClauseList items={o.outOfScope} empty="None." /></div>
        {o.crossRefs.length > 0 && (
          <div className="lg:col-span-3">
            <h3 className="mb-2 text-sm font-semibold">Buyer-prescribed content ({o.crossRefs.length})</h3>
            <ul className="text-sm">{o.crossRefs.map((x) => <li key={x.sectionId}><span className="font-mono text-xs">{x.clause}</span> {x.name} → {x.outlineNumber ?? 'not placed yet'}</li>)}</ul>
          </div>
        )}
      </CardBody>
    </Card>
  )
}

function ArchitectureCard({ rfp, o }: { rfp: RfpDetail; o: ProposalOutline }) {
  const a = o.architecture
  const [browse, setBrowse] = useState(false)
  const candidates = useArchitectureCandidates(rfp.id, browse)
  const act = useArchitectureAction(rfp.id)
  const toast = useToast()
  const chosen = !!(a.assetId || a.replaced)
  const onErr = (e: unknown) => toast.error(errorMessage(e))
  return (
    <Card>
      <CardHeader
        title="2.1 System architecture"
        description="Reused from the closest past proposal and adjusted by engineering. The customer export stays blocked until the drawing is reviewed or replaced."
        actions={chosen && (a.reviewed ? <Badge tone="success">Reviewed{a.reviewedBy ? ` by ${a.reviewedBy}` : ''}</Badge> : <Badge tone="warning">Not reviewed</Badge>)}
      />
      <CardBody className="space-y-4">
        {chosen ? (
          <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <img src={`${API_BASE}/rfps/${rfp.id}/outline/architecture/image?v=${o.version}`} alt="Selected architecture drawing" className="max-h-72 rounded border border-border object-contain" />
            <div className="space-y-2 text-sm">
              <p>{a.replaced ? 'Engineering drawing uploaded for this tender.' : <>From <strong>{a.sourceName}</strong>{a.caption ? ` — ${a.caption}` : ''}</>}</p>
              {a.flaggedNames.length > 0 && (
                <p className="flex items-start gap-2 text-amber-800"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />Labels that may name another customer or site: {a.flaggedNames.join(', ')}</p>
              )}
              {o.canEdit && (
                <div className="flex flex-wrap gap-2">
                  {!a.reviewed && <Button size="sm" icon={<CheckCircle2 className="h-4 w-4" />} loading={act.isPending} onClick={() => act.mutate({ reviewed: true }, { onError: onErr })}>Mark reviewed</Button>}
                  {a.reviewed && !a.replaced && <Button size="sm" variant="secondary" onClick={() => act.mutate({ reviewed: false }, { onError: onErr })}>Mark not reviewed</Button>}
                </div>
              )}
            </div>
          </div>
        ) : (
          <p className="text-sm text-muted">No drawing selected yet.</p>
        )}
        {o.canEdit && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" icon={<RefreshCw className="h-4 w-4" />} onClick={() => setBrowse(true)}>Find past drawings</Button>
            <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border border-border bg-white px-3 text-sm shadow-sm hover:bg-slate-50">
              <ImageUp className="h-4 w-4" /> Upload engineering drawing
              <input type="file" accept="image/png,image/jpeg" className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; if (f) act.mutate({ file: f }, { onSuccess: () => toast.success('Drawing uploaded.'), onError: onErr }) }} />
            </label>
          </div>
        )}
        {browse && (candidates.isPending ? <Spinner className="text-brand" /> : candidates.isError ? <ErrorState error={candidates.error} /> : candidates.data.length === 0 ? (
          <p className="text-sm text-muted">No architecture drawings were found in Word proposals in the library.</p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {candidates.data.map((c) => (
              <button key={c.assetId} type="button" className="rounded border border-border p-2 text-left text-xs hover:border-brand" onClick={() => act.mutate({ assetId: c.assetId }, { onSuccess: () => setBrowse(false), onError: onErr })}>
                <img src={`${API_BASE}/rfps/${rfp.id}/outline/architecture/image?assetId=${c.assetId}`} alt={c.caption ?? 'Architecture drawing'} className="mb-1 h-28 w-full object-contain" />
                <span className="font-medium">{c.itemName}</span>
                {c.flaggedNames.length > 0 && <span className="block text-amber-800">Flags: {c.flaggedNames.slice(0, 4).join(', ')}</span>}
              </button>
            ))}
          </div>
        ))}
        {a.checklist.length > 0 && (
          <details className="text-sm"><summary className="cursor-pointer">Tender clauses the drawing must satisfy ({a.checklist.length})</summary><ClauseList items={a.checklist} empty="" /></details>
        )}
      </CardBody>
    </Card>
  )
}

function ExportCard({ rfp }: { rfp: RfpDetail }) {
  const exp = useOutlineExport(rfp.id)
  const toast = useToast()
  const [pdf, setPdf] = useState(false)
  const [generate, setGenerate] = useState(true)
  const [blocked, setBlocked] = useState<string | null>(null)
  const [reason, setReason] = useState('')
  const run = (variant: 'internal' | 'customer', overrideReason?: string) =>
    exp.mutate(
      { variant, includePdf: pdf, generate, overrideReason: overrideReason ?? null },
      {
        onSuccess: () => { setBlocked(null); toast.success('Export started. It appears in the Export tab history when ready.') },
        onError: (e) => {
          if (e instanceof ApiError && e.code === 'export_blocked') setBlocked(e.message)
          else toast.error(errorMessage(e))
        },
      },
    )
  return (
    <Card>
      <CardHeader title="Generate" description="Internal draft: the full template with guidance, owners and held items. Customer export: the buyer's view, with every internal note removed, plus the compliance workbook." />
      <CardBody className="space-y-3">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={generate} onChange={(e) => setGenerate(e.target.checked)} /> Write the 'Generated' text with AI (cached per section; names, prices and figures stay blank)</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={pdf} onChange={(e) => setPdf(e.target.checked)} /> Also produce a PDF</label>
        <div className="flex flex-wrap gap-2">
          <Button icon={<FileDown className="h-4 w-4" />} loading={exp.isPending} onClick={() => run('internal')}>Internal draft</Button>
          <Button variant="secondary" icon={<FileDown className="h-4 w-4" />} loading={exp.isPending} onClick={() => run('customer')}>Customer export</Button>
        </div>
        {blocked && (
          <div className="space-y-2 rounded-md bg-amber-50 p-3 text-sm text-amber-900" role="alert">
            <p>{blocked}</p>
            <Field label="Export anyway — reason (needs the override permission)">{(id) => <Input id={id} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />}</Field>
            <Button size="sm" variant="danger" disabled={reason.trim().length < 10} onClick={() => run('customer', reason.trim())}>Export with open issues</Button>
          </div>
        )}
      </CardBody>
    </Card>
  )
}
