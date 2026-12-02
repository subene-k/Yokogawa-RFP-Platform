import { Link } from '@tanstack/react-router'
import { AlertTriangle, CheckCircle2, Download, FileSpreadsheet, FileText, RefreshCw, ShieldCheck, Sparkles } from 'lucide-react'
import { useMemo, useState } from 'react'

import type { ComplianceOverview, ComplianceRow, RfpDetail } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState, errorMessage } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import {
  AI_STATUS_LABEL,
  AI_STATUS_TONE,
  VERIFICATION_LABEL,
  downloadComplianceMatrix,
  useAssessAll,
  useAssessSection,
  useChooseVocabulary,
  useCompliance,
  useUpdateRow,
  useVerifyRow,
} from './compliance.api'

type Filter = 'all' | 'attention' | 'unverified' | 'skipped'

const needsAttention = (r: ComplianceRow) =>
  !r.skipped &&
  (!r.verdict ||
    r.verdict.stale ||
    ['partially_compliant', 'non_compliant', 'missing', 'requires_manual_check'].includes(r.verdict.aiStatus))

export function ComplianceTab({ rfp }: { rfp: RfpDetail }) {
  const data = useCompliance(rfp.id)
  const [filter, setFilter] = useState<Filter>('all')
  const [q, setQ] = useState('')
  const [editing, setEditing] = useState<ComplianceRow | null>(null)
  const [verifying, setVerifying] = useState<ComplianceRow | null>(null)
  const rows = useMemo(() => {
    const all = data.data?.rows ?? []
    const term = q.trim().toLowerCase()
    return all.filter((r) => {
      if (filter === 'attention' && !needsAttention(r)) return false
      if (filter === 'unverified' && (r.skipped || !r.code || r.verification === 'verified')) return false
      if (filter === 'skipped' && !r.skipped) return false
      if (filter !== 'skipped' && filter !== 'all' && r.skipped) return false
      return !term || `${r.number ?? r.path} ${r.name} ${r.requirementText}`.toLowerCase().includes(term)
    })
  }, [data.data, filter, q])

  if (data.isPending) return <div className="p-8 text-center"><Spinner className="text-brand" /></div>
  if (data.isError) return <Card><ErrorState error={data.error} onRetry={() => void data.refetch()} /></Card>
  const c = data.data
  return (
    <div className="space-y-4">
      <ControlsCard c={c} rfpId={rfp.id} />
      <StatsRow c={c} />
      <Card>
        <CardHeader
          title="Compliance matrix"
          description="AI assessment is advisory. The customer-facing code and remark are set by the bid team and verified by a reviewer."
        />
        <CardBody className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <div role="tablist" aria-label="Compliance filter" className="inline-flex rounded-md border border-border p-0.5">
              {(
                [
                  ['all', 'All'],
                  ['attention', 'Needs attention'],
                  ['unverified', 'Not verified'],
                  ['skipped', 'Skipped'],
                ] as const
              ).map(([k, label]) => (
                <button key={k} role="tab" type="button" aria-selected={filter === k} onClick={() => setFilter(k)}
                  className={`rounded px-3 py-1 text-sm ${filter === k ? 'bg-primary text-white' : 'text-ink hover:bg-slate-50'}`}>
                  {label}
                </button>
              ))}
            </div>
            <Input aria-label="Search requirements" placeholder="Search requirements" className="h-8 w-60" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          {c.rows.length === 0 ? (
            <EmptyState title="No requirements yet" description="Extract or add requirements on the Requirements tab first." />
          ) : rows.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted">No rows match this filter.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1100px] text-left text-sm" aria-label="Compliance matrix">
                <thead className="border-b border-border text-xs tracking-wide text-slate-600 uppercase">
                  <tr>
                    <th className="px-2 py-2">§</th>
                    <th className="px-2 py-2">Requirement</th>
                    <th className="px-2 py-2">Answer</th>
                    <th className="px-2 py-2">AI assessment</th>
                    <th className="px-2 py-2">Statement</th>
                    <th className="px-2 py-2">Verification</th>
                    <th className="px-2 py-2">Evidence</th>
                    <th className="px-2 py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <MatrixRow key={r.sectionId} r={r} c={c} rfpId={rfp.id} onEdit={() => setEditing(r)} onVerify={() => setVerifying(r)} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardBody>
      </Card>
      {editing && <StatementModal row={editing} c={c} rfpId={rfp.id} onClose={() => setEditing(null)} />}
      {verifying && <VerifyModal row={verifying} rfpId={rfp.id} onClose={() => setVerifying(null)} />}
    </div>
  )
}

function ControlsCard({ c, rfpId }: { c: ComplianceOverview; rfpId: string }) {
  const toast = useToast()
  const assess = useAssessAll(rfpId)
  const choose = useChooseVocabulary(rfpId)
  const [override, setOverride] = useState(false)
  const [reason, setReason] = useState('')
  const [exportVocab, setExportVocab] = useState('')
  const [internal, setInternal] = useState(false)
  const [exporting, setExporting] = useState<'xlsx' | 'docx' | null>(null)
  const run = c.run
  const busy = run?.status === 'running'

  const doExport = async (format: 'xlsx' | 'docx') => {
    setExporting(format)
    try {
      const { unverified } = await downloadComplianceMatrix(rfpId, { format, vocabularyId: exportVocab || undefined, internal: format === 'xlsx' && internal })
      toast.success(unverified ? `Exported. ${unverified} statement(s) are not verified yet.` : 'Exported.')
    } catch (e) {
      toast.error(errorMessage(e))
    } finally {
      setExporting(null)
    }
  }

  return (
    <Card>
      <CardBody className="space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Compliance vocabulary">
            {(id) => (
              <Select id={id} className="h-9 w-72" value={c.vocabulary.id} disabled={!c.canChangeVocabulary || choose.isPending}
                onChange={(e) => choose.mutate(e.target.value, { onSuccess: () => toast.success('Vocabulary changed; statements were converted where possible.'), onError: (err) => toast.error(errorMessage(err)) })}>
                {c.vocabularies.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
              </Select>
            )}
          </Field>
          <div className="flex-1" />
          <Button icon={<Sparkles className="h-4 w-4" />} disabled={!c.canRun || busy || !c.gate.ready} loading={assess.isPending}
            onClick={() => assess.mutate(undefined, { onSuccess: () => toast.success('Assessment started.'), onError: (e) => toast.error(errorMessage(e)) })}>
            {c.stats.assessed ? 'Re-assess all' : 'Assess all'}
          </Button>
          {!c.gate.ready && c.canRun && c.canOverride && c.gate.unanswered > 0 && (
            <Button variant="secondary" onClick={() => setOverride(true)} disabled={busy}>Assess anyway…</Button>
          )}
        </div>
        <p className="text-xs text-muted">
          Codes: {c.vocabulary.codes.map((x) => `${x.code} = ${x.label}`).join(' · ')}
        </p>
        {!c.aiEnabled && <p className="text-sm text-muted">AI is switched off for this deployment; statements and verification still work.</p>}
        {!c.gate.ready && c.gate.unanswered > 0 && (
          <p className="flex items-center gap-2 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900" role="status">
            <AlertTriangle className="h-4 w-4" aria-hidden />
            The full assessment is available once every requirement has an answer — {c.gate.unanswered} still without one. Single rows can be assessed from their section.
          </p>
        )}
        {run && (
          <div className="flex flex-wrap items-center gap-3 rounded-md border border-border px-3 py-2 text-sm" role="status" aria-label="Assessment progress">
            {busy ? <Spinner className="text-brand" /> : run.status === 'failed' ? <AlertTriangle className="h-4 w-4 text-red-600" aria-hidden /> : <CheckCircle2 className="h-4 w-4 text-green-600" aria-hidden />}
            <span>
              {busy ? `Assessing ${run.done + run.failed} of ${run.total}…` : run.status === 'failed' ? 'Assessment failed' : `Last assessment: ${run.done} of ${run.total} assessed`}
              {run.scope === 'section' ? ' (one requirement)' : ''}
            </span>
            {run.error && <span className="text-red-700">{run.error}</span>}
            {run.overrideReason && <span className="text-muted">Started before every answer existed: {run.overrideReason}</span>}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
          <span className="text-sm font-medium">Export matrix</span>
          <Select aria-label="Export vocabulary" className="h-8 w-60" value={exportVocab} onChange={(e) => setExportVocab(e.target.value)}>
            <option value="">In the RFP's vocabulary</option>
            {c.vocabularies.filter((v) => v.id !== c.vocabulary.id).map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </Select>
          <label className="flex items-center gap-1.5 text-sm text-muted">
            <input type="checkbox" checked={internal} onChange={(e) => setInternal(e.target.checked)} /> Add internal review sheet
          </label>
          <Button size="sm" variant="secondary" icon={<FileSpreadsheet className="h-4 w-4" />} loading={exporting === 'xlsx'} onClick={() => void doExport('xlsx')}>Excel</Button>
          <Button size="sm" variant="secondary" icon={<FileText className="h-4 w-4" />} loading={exporting === 'docx'} onClick={() => void doExport('docx')}>Word</Button>
          <Download className="h-4 w-4 text-slate-400" aria-hidden />
        </div>
      </CardBody>
      <Modal open={override} onOpenChange={setOverride} title="Assess before every requirement has an answer"
        description="Requirements without an answer are recorded as missing. Your reason is kept in the audit log."
        footer={<>
          <Button variant="secondary" onClick={() => setOverride(false)}>Cancel</Button>
          <Button disabled={!reason.trim()} loading={assess.isPending}
            onClick={() => assess.mutate(reason.trim(), { onSuccess: () => { toast.success('Assessment started.'); setOverride(false); setReason('') }, onError: (e) => toast.error(errorMessage(e)) })}>
            Assess anyway
          </Button>
        </>}>
        <Field label="Reason" required>{(id) => <Input id={id} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />}</Field>
      </Modal>
    </Card>
  )
}

function Stat({ label, value, hint, tone }: { label: string; value: string | number; hint?: string; tone?: 'danger' | 'warning' | 'success' }) {
  const color = tone === 'danger' ? 'text-red-700' : tone === 'warning' ? 'text-amber-700' : tone === 'success' ? 'text-green-700' : 'text-ink'
  return (
    <Card>
      <CardBody className="py-3">
        <div className="text-xs tracking-wide text-slate-600 uppercase">{label}</div>
        <div className={`text-2xl font-semibold ${color}`}>{value}</div>
        {hint && <div className="text-xs text-muted">{hint}</div>}
      </CardBody>
    </Card>
  )
}

export function StatsRow({ c }: { c: ComplianceOverview }) {
  const s = c.stats
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8" aria-label="Compliance statistics">
      <Stat label="Compliance score" value={s.score === null || s.score === undefined ? '—' : `${s.score}%`} hint={`${s.assessable} assessable`} tone={s.score !== null && s.score !== undefined && s.score >= 80 ? 'success' : undefined} />
      <Stat label="Fully" value={s.fully} tone="success" />
      <Stat label="Partial" value={s.partially} tone={s.partially ? 'warning' : undefined} />
      <Stat label="Non / missing" value={s.nonCompliant + s.missing} tone={s.nonCompliant + s.missing ? 'danger' : undefined} />
      <Stat label="High risk" value={s.highRisk} tone={s.highRisk ? 'danger' : undefined} />
      <Stat label="Manual / skipped" value={`${s.manual} / ${s.skipped}`} hint={s.notAssessed ? `${s.notAssessed} not assessed` : undefined} />
      <Stat label="Verified" value={`${s.verified} / ${s.withCode}`} hint={s.stale ? `${s.stale} stale assessment(s)` : 'statements with a code'} tone={s.stale ? 'warning' : undefined} />
      <Stat label="Missing evidence" value={s.missingEvidence} tone={s.missingEvidence ? 'warning' : undefined} />
    </div>
  )
}

function MatrixRow({ r, c, rfpId, onEdit, onVerify }: { r: ComplianceRow; c: ComplianceOverview; rfpId: string; onEdit: () => void; onVerify: () => void }) {
  const toast = useToast()
  const update = useUpdateRow(rfpId, r.sectionId)
  const assess = useAssessSection(rfpId, r.sectionId)
  const v = r.verdict
  const busy = c.run?.status === 'running'
  return (
    <tr className={`border-b border-border align-top ${r.skipped ? 'opacity-60' : ''}`} data-testid="compliance-row">
      <td className="px-2 py-2 font-mono text-xs whitespace-nowrap">{r.number ?? r.path}</td>
      <td className="max-w-[260px] px-2 py-2">
        <Link to="/rfps/$rfpId/sections/$sectionId" params={{ rfpId, sectionId: r.sectionId }} className="font-medium text-primary hover:underline">{r.name}</Link>
        <div className="mt-0.5 line-clamp-3 text-xs text-muted">{r.requirementText}</div>
        {r.requiredLevel === 'mandatory' && <Badge tone="danger" className="mt-1">Mandatory</Badge>}
      </td>
      <td className="max-w-[240px] px-2 py-2 text-xs">{r.hasResponse ? <span className="line-clamp-4">{r.responseExcerpt}</span> : <span className="text-muted">No answer yet</span>}</td>
      <td className="max-w-[260px] px-2 py-2">
        {v ? (
          <div className="space-y-1">
            <div className="flex flex-wrap gap-1">
              <Badge tone={AI_STATUS_TONE[v.aiStatus]}>{AI_STATUS_LABEL[v.aiStatus]}</Badge>
              <Badge tone={v.risk === 'high' ? 'danger' : v.risk === 'medium' ? 'warning' : 'neutral'}>{v.risk} risk</Badge>
              {v.stale && <Badge tone="warning">Stale</Badge>}
              {v.downgraded && <Badge tone="info">No evidence</Badge>}
            </div>
            <p className="text-xs">{v.reason}</p>
            {v.suggestedFix && <p className="text-xs text-muted">Fix: {v.suggestedFix}</p>}
          </div>
        ) : (
          <span className="text-xs text-muted">Not assessed</span>
        )}
      </td>
      <td className="max-w-[220px] px-2 py-2">
        {r.code ? (
          <div className="space-y-1">
            <Badge tone="brand">{r.code}{r.codeLabel ? ` · ${r.codeLabel}` : ''}</Badge>
            {r.remark && <p className="text-xs">{r.remark}</p>}
            {r.impact && <p className="text-xs text-muted">Impact: {r.impact}</p>}
          </div>
        ) : v?.suggestedCode ? (
          <span className="text-xs text-muted">AI suggests {v.suggestedCode}</span>
        ) : (
          <span className="text-xs text-muted">—</span>
        )}
      </td>
      <td className="px-2 py-2 text-xs">
        {r.code ? (
          <div className="space-y-1">
            <Badge tone={r.verification === 'verified' ? 'success' : r.verification === 'rejected' ? 'danger' : 'neutral'}>{VERIFICATION_LABEL[r.verification]}</Badge>
            {r.changedSinceVerification && <div className="text-amber-700">Answer changed since verification</div>}
            {r.verifiedBy && <div className="text-muted">by {r.verifiedBy.displayName}</div>}
          </div>
        ) : (
          <span className="text-muted">—</span>
        )}
      </td>
      <td className="px-2 py-2 text-xs whitespace-nowrap">
        {r.evidenceCount ? `${r.evidenceCount} linked` : r.evidenceRequired ? <span className="text-amber-700">Missing</span> : <span className="text-muted">—</span>}
      </td>
      <td className="px-2 py-2 text-right whitespace-nowrap">
        <div className="flex justify-end gap-1">
          {r.capabilities.canEdit && !r.skipped && <Button size="sm" variant="secondary" onClick={onEdit}>Statement</Button>}
          {r.capabilities.canVerify && !r.skipped && (
            <Button size="sm" variant="secondary" icon={<ShieldCheck className="h-4 w-4" />} onClick={onVerify} aria-label={`Verify ${r.name}`}>Verify</Button>
          )}
          {r.capabilities.canAssess && !r.skipped && c.aiEnabled && (
            <Button size="sm" variant="ghost" icon={<RefreshCw className="h-4 w-4" />} aria-label={`Re-assess ${r.name}`} disabled={busy} loading={assess.isPending}
              onClick={() => assess.mutate(undefined, { onError: (e) => toast.error(errorMessage(e)) })} />
          )}
          {r.capabilities.canSkip && (
            <Button size="sm" variant="ghost" loading={update.isPending}
              onClick={() => update.mutate({ skipped: !r.skipped }, { onError: (e) => toast.error(errorMessage(e)) })}>
              {r.skipped ? 'Unskip' : 'Skip'}
            </Button>
          )}
        </div>
      </td>
    </tr>
  )
}

export function StatementModal({ row, c, rfpId, onClose }: { row: ComplianceRow; c: Pick<ComplianceOverview, 'vocabulary'>; rfpId: string; onClose: () => void }) {
  const toast = useToast()
  const update = useUpdateRow(rfpId, row.sectionId)
  const [code, setCode] = useState(row.code ?? '')
  const [remark, setRemark] = useState(row.remark ?? '')
  const [impact, setImpact] = useState(row.impact ?? '')
  const suggestion = row.verdict?.suggestedCode
  const save = (body: Parameters<typeof update.mutate>[0]) =>
    update.mutate(body, { onSuccess: () => { toast.success('Statement saved. It needs verification by a reviewer.'); onClose() }, onError: (e) => toast.error(errorMessage(e)) })
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={`Compliance statement · ${row.number ?? row.path} ${row.name}`}
      description="The customer-facing code and clarification. Any change resets the verification."
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        {row.code && <Button variant="ghost" onClick={() => save({ clearCode: true, remark: '', impact: '' })}>Clear</Button>}
        <Button disabled={!code} loading={update.isPending} onClick={() => save({ code, remark, impact })}>Save statement</Button>
      </>}>
      <div className="space-y-3">
        {suggestion && (
          <div className="flex items-center justify-between gap-2 rounded-md bg-slate-50 px-3 py-2 text-sm">
            <span>AI suggests <strong>{suggestion}</strong>{row.verdict?.suggestedRemark ? ` — ${row.verdict.suggestedRemark}` : ''}</span>
            <Button size="sm" variant="secondary" onClick={() => save({ acceptSuggestion: true })}>Use suggestion</Button>
          </div>
        )}
        <Field label="Code" required>
          {(id) => (
            <Select id={id} value={code} onChange={(e) => setCode(e.target.value)}>
              <option value="">Choose…</option>
              {c.vocabulary.codes.map((x) => <option key={x.code} value={x.code}>{x.code} — {x.label}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Clarification / remark">
          {(id) => <textarea id={id} rows={4} value={remark} onChange={(e) => setRemark(e.target.value)} className="block w-full rounded-md border border-border px-3 py-2 text-sm" maxLength={4000} />}
        </Field>
        <Field label="Cost / schedule impact (deviation list)">{(id) => <Input id={id} value={impact} onChange={(e) => setImpact(e.target.value)} maxLength={500} />}</Field>
      </div>
    </Modal>
  )
}

export function VerifyModal({ row, rfpId, onClose }: { row: ComplianceRow; rfpId: string; onClose: () => void }) {
  const toast = useToast()
  const verify = useVerifyRow(rfpId, row.sectionId)
  const [comment, setComment] = useState('')
  const decide = (decision: 'verified' | 'rejected') =>
    verify.mutate({ decision, comment: comment || null }, { onSuccess: () => { toast.success(decision === 'verified' ? 'Verified.' : 'Rejected.'); onClose() }, onError: (e) => toast.error(errorMessage(e)) })
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={`Verify · ${row.number ?? row.path} ${row.name}`}
      description={`Statement: ${row.code}${row.codeLabel ? ` (${row.codeLabel})` : ''}${row.remark ? ` — ${row.remark}` : ''}`}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button variant="danger" loading={verify.isPending} onClick={() => decide('rejected')}>Reject</Button>
        <Button loading={verify.isPending} onClick={() => decide('verified')}>Verify</Button>
      </>}>
      <div className="space-y-3 text-sm">
        <p className="text-muted">Answer v{row.responseVersion ?? '—'}: {row.responseExcerpt ?? 'No answer yet'}</p>
        <Field label="Comment (optional)">{(id) => <Input id={id} value={comment} onChange={(e) => setComment(e.target.value)} maxLength={500} />}</Field>
      </div>
    </Modal>
  )
}
