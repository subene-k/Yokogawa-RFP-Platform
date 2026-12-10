import { Link } from '@tanstack/react-router'
import { AlertTriangle, CheckCircle2, Download, Eye, FileDown, Library, RefreshCw, ShieldAlert, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'

import type { ExportReadiness, ExportRequest, ExportVersion, RfpDetail } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState, InlineError, errorMessage } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime } from '@/lib/cn'
import { OutlineView } from '@/pages/export/ExportTemplatesPage'
import {
  downloadFile,
  useCreateExport,
  useExportAction,
  useExportHistory,
  useExportOptions,
  useExportPreview,
  useReadiness,
} from '@/pages/export/export.api'

const STATUS_TONE: Record<string, 'success' | 'warning' | 'danger' | 'neutral' | 'info'> = {
  queued: 'info',
  rendering: 'info',
  ready: 'success',
  failed: 'danger',
}

/** RFP → Export: readiness validation, generation (template DOCX + PDF, or the customer's Excel filled in place),
 * history with downloads, preview, publish to library, regenerate and delete. */
export function ExportTab({ rfp }: { rfp: RfpDetail }) {
  const options = useExportOptions(rfp.id)
  const history = useExportHistory(rfp.id)
  const [kind, setKind] = useState<'proposal' | 'questionnaire'>('proposal')
  const [templateId, setTemplateId] = useState('')
  const [fileId, setFileId] = useState('')
  const [includePdf, setIncludePdf] = useState(false) // PDF only when asked: LibreOffice is the slowest step
  const [includeCompliance, setIncludeCompliance] = useState<boolean | null>(null)
  const [values, setValues] = useState<Record<string, string>>({})
  const [debounced, setDebounced] = useState<Record<string, string>>({})
  useEffect(() => {
    const t = setTimeout(() => setDebounced(values), 400)
    return () => clearTimeout(t)
  }, [values])
  const opt = options.data
  const chosenTemplate = templateId || opt?.templates[0]?.id || ''
  const chosenFile = fileId || opt?.questionnaires[0]?.fileId || ''
  const request: ExportRequest | null = useMemo(() => {
    if (!opt) return null
    if (kind === 'proposal' && !chosenTemplate) return null
    if (kind === 'questionnaire' && !chosenFile) return null
    return {
      kind,
      templateId: kind === 'proposal' ? chosenTemplate : null,
      fileId: kind === 'questionnaire' ? chosenFile : null,
      includePdf: kind === 'proposal' && includePdf && opt.pdfAvailable,
      includeCompliance,
      values: debounced,
    } as ExportRequest
  }, [opt, kind, chosenTemplate, chosenFile, includePdf, includeCompliance, debounced])
  const readiness = useReadiness(rfp.id, request)

  if (options.isPending) return <Spinner className="text-brand" />
  if (options.isError) return <ErrorState error={options.error} onRetry={() => void options.refetch()} />

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <Card>
        <CardHeader title="New export" description="Choose what to produce. Nothing is generated until you click Generate." />
        <CardBody className="space-y-4">
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Export kind">
            <Button size="sm" variant={kind === 'proposal' ? 'primary' : 'secondary'} role="radio" aria-checked={kind === 'proposal'} onClick={() => setKind('proposal')}>Proposal in a Word template</Button>
            <Button size="sm" variant={kind === 'questionnaire' ? 'primary' : 'secondary'} role="radio" aria-checked={kind === 'questionnaire'} onClick={() => setKind('questionnaire')} disabled={opt!.questionnaires.length === 0}
              title={opt!.questionnaires.length === 0 ? 'No requirements were extracted from an Excel file of this RFP.' : undefined}>
              Fill the customer's Excel questionnaire
            </Button>
          </div>
          {kind === 'proposal' ? (
            opt!.templates.length === 0 ? (
              <EmptyState title="No template available" description="An Admin uploads and accepts export templates for this RFP's domain in Settings → Export Templates." />
            ) : (
              <>
                <Field label="Template">
                  {(id) => (
                    <Select id={id} value={chosenTemplate} onChange={(e) => { setTemplateId(e.target.value); setValues({}) }}>
                      {opt!.templates.map((t) => (
                        <option key={t.id} value={t.id}>{t.name} (v{t.versionNo}, {t.isShared ? 'shared' : t.domainCode}){t.suggested ? ' — suggested' : ''}</option>
                      ))}
                    </Select>
                  )}
                </Field>
                <div className="flex flex-wrap gap-4 text-sm">
                  <label className="flex items-center gap-2"><input type="checkbox" checked={includePdf && opt!.pdfAvailable} disabled={!opt!.pdfAvailable} onChange={(e) => setIncludePdf(e.target.checked)} /> Also produce a PDF{opt!.pdfAvailable ? '' : ' (not available on this server)'}</label>
                  <label className="flex items-center gap-2"><input type="checkbox" checked={includeCompliance ?? false} onChange={(e) => setIncludeCompliance(e.target.checked)} /> Include compliance statements</label>
                </div>
              </>
            )
          ) : (
            <Field label="Excel questionnaire">
              {(id) => (
                <Select id={id} value={chosenFile} onChange={(e) => setFileId(e.target.value)}>
                  {opt!.questionnaires.map((q) => <option key={q.fileId} value={q.fileId}>{q.filename} ({q.requirements} requirements)</option>)}
                </Select>
              )}
            </Field>
          )}
          {request && <ReadinessPanel rfp={rfp} request={request} readiness={readiness} values={values} setValues={setValues} canExport={opt!.canExport} />}
        </CardBody>
      </Card>
      <History rfpId={rfp.id} history={history} canExport={opt!.canExport} canOverride={opt!.canOverride} />
    </div>
  )
}

function ReadinessPanel({
  rfp,
  request,
  readiness,
  values,
  setValues,
  canExport,
}: {
  rfp: RfpDetail
  request: ExportRequest
  readiness: ReturnType<typeof useReadiness>
  values: Record<string, string>
  setValues: (v: Record<string, string>) => void
  canExport: boolean
}) {
  const toast = useToast()
  const create = useCreateExport(rfp.id)
  const [overrideOpen, setOverrideOpen] = useState(false)
  const r: ExportReadiness | undefined = readiness.data
  const generate = (reason?: string) =>
    create.mutate({ ...request, values, override: reason ? { reason } : null } as ExportRequest, {
      onSuccess: (e) => {
        setOverrideOpen(false)
        toast.success(`Export v${e.versionNo} is being generated.`)
      },
      onError: (e) => toast.error(errorMessage(e)),
    })
  if (readiness.isPending) return <div className="flex items-center gap-2 text-sm text-muted"><Spinner size="sm" /> Checking readiness…</div>
  if (readiness.isError) return <ErrorState error={readiness.error} onRetry={() => void readiness.refetch()} />
  if (!r) return null
  const asks = r.placeholders.filter((p) => p.binding === 'ask' || p.needsValue)
  const blocking = r.checks.filter((c) => c.blocking)
  return (
    <div className="space-y-4">
      {asks.length > 0 && (
        <fieldset className="space-y-2">
          <legend className="text-xs font-semibold tracking-wide text-slate-600 uppercase">Values for this export</legend>
          {asks.map((p) => (
            <div key={p.token} className="grid grid-cols-[10rem_1fr] items-center gap-2 text-sm">
              <label htmlFor={`ph-${p.token}`} className="font-mono text-xs">{p.token}</label>
              <Input id={`ph-${p.token}`} className="h-8" maxLength={500} value={values[p.token] ?? p.value ?? ''} invalid={p.needsValue && !values[p.token]}
                onChange={(e) => setValues({ ...values, [p.token]: e.target.value })} placeholder={p.label} />
            </div>
          ))}
        </fieldset>
      )}
      {r.hardBlock ? (
        <p className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800"><ShieldAlert className="mt-0.5 h-4 w-4" aria-hidden /> {r.hardBlock}</p>
      ) : (
        <div className={`rounded-md border px-3 py-2 text-sm ${r.ready ? 'border-emerald-200 bg-emerald-50 text-emerald-900' : 'border-amber-200 bg-amber-50 text-amber-900'}`} aria-label="Export readiness">
          <div className="mb-1 flex items-center gap-2 font-semibold">
            {r.ready ? <CheckCircle2 className="h-4 w-4" aria-hidden /> : <AlertTriangle className="h-4 w-4" aria-hidden />}
            {r.ready ? 'Ready to export' : `Not ready to export: ${blocking.length} open issue${blocking.length === 1 ? '' : 's'}`}
          </div>
          <ul className="space-y-1">
            {r.checks.map((c) => (
              <li key={c.key}>
                <details>
                  <summary className={`cursor-pointer ${c.blocking ? 'font-medium' : 'text-muted'}`}>{c.blocking ? '✖' : '✔'} {c.label}: {c.count}</summary>
                  {c.items.length > 0 && (
                    <ul className="mt-1 ml-5 list-disc text-xs">
                      {c.items.map((i) => (
                        <li key={`${c.key}-${i.sectionId}-${i.path}`}>
                          {i.sectionId ? <Link to="/rfps/$rfpId/sections/$sectionId" params={{ rfpId: rfp.id, sectionId: i.sectionId }} className="text-primary hover:underline">{i.path} {i.name}</Link> : `${i.path} ${i.name}`}
                        </li>
                      ))}
                      {c.count > c.items.length && <li>… and {c.count - c.items.length} more</li>}
                    </ul>
                  )}
                </details>
              </li>
            ))}
          </ul>
          {r.warnings.length > 0 && <ul className="mt-2 list-disc pl-5 text-xs" aria-label="Export warnings">{r.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        </div>
      )}
      {!canExport ? (
        <p className="text-sm text-muted">You can see the export history, but generating and downloading exports needs the Export RFP permission.</p>
      ) : r.hardBlock ? null : r.ready ? (
        <Button icon={<FileDown className="h-4 w-4" />} loading={create.isPending} onClick={() => generate()}>Generate export</Button>
      ) : r.canOverride ? (
        <Button variant="danger" icon={<ShieldAlert className="h-4 w-4" />} onClick={() => setOverrideOpen(true)}>Export anyway…</Button>
      ) : (
        <p className="text-sm text-muted">Resolve the issues above, or ask an Admin to export with an override.</p>
      )}
      {overrideOpen && <OverrideModal count={blocking.length} pending={create.isPending} onCancel={() => setOverrideOpen(false)} onConfirm={(reason) => generate(reason)} />}
    </div>
  )
}

function OverrideModal({ count, pending, onCancel, onConfirm }: { count: number; pending: boolean; onCancel: () => void; onConfirm: (reason: string) => void }) {
  const [reason, setReason] = useState('')
  const ok = reason.trim().length >= 10
  return (
    <Modal
      open
      onOpenChange={(o) => !o && onCancel()}
      title="Export despite open issues"
      description={`${count} blocking check${count === 1 ? '' : 's'} will be bypassed. Your name, the reason and the bypassed checks are recorded in the audit log.`}
      footer={<><Button variant="secondary" onClick={onCancel}>Cancel</Button><Button variant="danger" disabled={!ok} loading={pending} onClick={() => onConfirm(reason.trim())}>Export with override</Button></>}
    >
      <Field label="Reason" required hint="At least 10 characters, e.g. 'Draft for internal review, not for the customer'.">
        {(id, d) => <textarea id={id} aria-describedby={d} rows={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} className="block w-full rounded-md border border-border px-3 py-2 text-sm" />}
      </Field>
    </Modal>
  )
}

function History({ rfpId, history, canExport, canOverride }: { rfpId: string; history: ReturnType<typeof useExportHistory>; canExport: boolean; canOverride: boolean }) {
  const toast = useToast()
  const action = useExportAction(rfpId)
  const [preview, setPreview] = useState<ExportVersion | null>(null)
  const [regen, setRegen] = useState<ExportVersion | null>(null)
  const [error, setError] = useState<string | null>(null)
  const dl = (e: ExportVersion, fmt: 'docx' | 'pdf' | 'xlsx' | 'commercial') =>
    void downloadFile(`/exports/${e.id}/download?format=${fmt}`, `export-v${e.versionNo}.${fmt === 'commercial' ? 'docx' : fmt}`).catch((er) => toast.error(errorMessage(er)))
  const run = (a: Parameters<typeof action.mutate>[0], ok: string) =>
    action.mutate(a, { onSuccess: () => { setRegen(null); toast.success(ok) }, onError: (e) => setError(errorMessage(e)) })
  return (
    <Card>
      <CardHeader title="History" description="Every generated version is kept with its template, options, validation result and any override." />
      <CardBody>
        <InlineError message={error} />
        {history.isPending ? <Spinner className="text-brand" /> : history.isError ? <ErrorState error={history.error} /> : history.data.length === 0 ? (
          <p className="text-sm text-muted">No exports yet.</p>
        ) : (
          <ol className="space-y-3" aria-label="Export history">
            {history.data.map((e) => {
              const s = e.stats as Record<string, unknown>
              const synth = (s.synthesis as { chapter: string; status: string }[] | undefined) ?? []
              return (
                <li key={e.id} className="rounded-md border border-border p-3" data-testid="export-version">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">v{e.versionNo}</span>
                      <Badge tone={STATUS_TONE[e.status] ?? 'neutral'}>{e.status}</Badge>
                      {(e.status === 'queued' || e.status === 'rendering') && <Spinner size="sm" />}
                      {e.kind === 'questionnaire' && <Badge tone="info">Excel questionnaire</Badge>}
                      {e.overrideReason && <Badge tone="danger">Override</Badge>}
                      <span className="text-xs text-muted">{formatDateTime(e.createdAt)}{e.createdBy ? ` · ${e.createdBy.displayName}` : ''}</span>
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {e.downloads.includes('docx') && <Button size="sm" variant="secondary" icon={<Download className="h-4 w-4" />} disabled={!canExport} onClick={() => dl(e, 'docx')}>DOCX</Button>}
                      {e.downloads.includes('pdf') && <Button size="sm" variant="secondary" icon={<Download className="h-4 w-4" />} disabled={!canExport} onClick={() => dl(e, 'pdf')}>PDF</Button>}
                      {e.downloads.includes('xlsx') && <Button size="sm" variant="secondary" icon={<Download className="h-4 w-4" />} disabled={!canExport} onClick={() => dl(e, 'xlsx')}>XLSX</Button>}
                      {e.downloads.includes('commercial') && <Button size="sm" variant="secondary" icon={<Download className="h-4 w-4" />} disabled={!canExport} onClick={() => dl(e, 'commercial')}>Commercial DOCX</Button>}
                      {e.downloads.includes('docx') && <Button size="sm" variant="ghost" icon={<Eye className="h-4 w-4" />} onClick={() => setPreview(e)}>Preview</Button>}
                    </div>
                  </div>
                  <div className="mt-1.5 text-xs text-muted">
                    {e.templateName ? `${e.templateName} v${e.templateVersionNo} · hash ${e.templateSha256?.slice(0, 8)}…` : null}
                    {e.kind === 'proposal' && e.status === 'ready' && ` · placeholders filled ${String(s.placeholdersFilled ?? 0)} · housekeeping stripped ${Number(s.boilerplateStripped ?? 0) + Number(s.commentsRemoved ?? 0)} · ${String(s.requirements ?? 0)} requirements (${String(s.responseChapter ?? '')})`}
                    {e.kind === 'questionnaire' && e.status === 'ready' && ` · ${String(s.responsesFilled ?? 0)} answers filled · ${String(s.unmatchedCount ?? 0)} not matched`}
                    {e.pdfStatus !== 'none' && ` · PDF ${e.pdfStatus}`}
                  </div>
                  {synth.length > 0 && <div className="mt-1 text-xs text-muted">Written from answers: {synth.map((x) => `${x.chapter} (${x.status})`).join(' · ')}</div>}
                  {e.overrideReason && <div className="mt-1 text-xs text-red-800">Override by {e.overrideBy?.displayName}: “{e.overrideReason}”</div>}
                  {Array.isArray(s.warnings) && (s.warnings as string[]).length > 0 && <div className="mt-1 text-xs text-amber-800">{(s.warnings as string[]).join(' ')}</div>}
                  {typeof s.pdfNote === 'string' && <div className="mt-1 text-xs text-amber-800">{s.pdfNote}</div>}
                  {e.error && <div className="mt-1 text-xs text-red-800">{e.error}</div>}
                  {canExport && (
                    <div className="mt-2 flex flex-wrap gap-1 border-t border-border pt-2">
                      {e.kind === 'proposal' && e.status === 'ready' && !e.publishedItemId && (
                        <Button size="sm" variant="ghost" icon={<Library className="h-4 w-4" />} onClick={() => run({ kind: 'publish', id: e.id }, 'Published to the Content Library as a draft.')}>Publish to Library</Button>
                      )}
                      {e.publishedItemId && <Badge tone="success">In library</Badge>}
                      <Button size="sm" variant="ghost" icon={<RefreshCw className="h-4 w-4" />} onClick={() => setRegen(e)}>Regenerate</Button>
                      <Button size="sm" variant="ghost" icon={<Trash2 className="h-4 w-4" />} onClick={() => { if (window.confirm(`Delete export v${e.versionNo}? It stays in the audit log.`)) run({ kind: 'delete', id: e.id }, 'Export deleted.') }}>Delete</Button>
                    </div>
                  )}
                </li>
              )
            })}
          </ol>
        )}
      </CardBody>
      {preview && <PreviewModal exp={preview} onClose={() => setPreview(null)} />}
      {regen && <RegenerateModal exp={regen} canOverride={canOverride} pending={action.isPending} onCancel={() => setRegen(null)} onConfirm={(reason) => run({ kind: 'regenerate', id: regen.id, reason }, 'A new version is being generated.')} />}
    </Card>
  )
}

function RegenerateModal({ exp, canOverride, pending, onCancel, onConfirm }: { exp: ExportVersion; canOverride: boolean; pending: boolean; onCancel: () => void; onConfirm: (reason?: string) => void }) {
  const [reason, setReason] = useState('')
  return (
    <Modal open onOpenChange={(o) => !o && onCancel()} title={`Regenerate v${exp.versionNo}`}
      description="Creates a new version with the same template (its active version) and options, using the current answers. Validation runs again."
      footer={<><Button variant="secondary" onClick={onCancel}>Cancel</Button><Button loading={pending} onClick={() => onConfirm(reason.trim() || undefined)}>Regenerate</Button></>}>
      {canOverride && (
        <Field label="Override reason (only if issues are still open)">
          {(id) => <Input id={id} value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} />}
        </Field>
      )}
    </Modal>
  )
}

function PreviewModal({ exp, onClose }: { exp: ExportVersion; onClose: () => void }) {
  const p = useExportPreview(exp.id)
  return (
    <Modal open size="xl" onOpenChange={(o) => !o && onClose()} title={`Preview — v${exp.versionNo}`} description="Text and headings of the generated document (layout is shown in Word or the PDF).">
      {p.isPending ? <Spinner className="text-brand" /> : p.isError ? <ErrorState error={p.error} /> : <OutlineView items={p.data} />}
    </Modal>
  )
}
