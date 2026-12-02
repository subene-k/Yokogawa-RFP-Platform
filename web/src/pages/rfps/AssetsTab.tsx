import { AlertTriangle, Bot, Check, CornerDownRight, Download, FileText, Lock, Pencil, RefreshCw, Sparkles, Trash2 } from 'lucide-react'
import { Link } from '@tanstack/react-router'
import { useState, type ReactNode } from 'react'

import { ApiError } from '@/api/client'
import type { RfpDetail, RfpFile } from '@/api/types'
import { FileDropzone } from '@/components/rfp/FileDropzone'
import { Badge, type Tone } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatBytes, formatDate, FILE_ROLE, SCAN_STATUS } from '@/lib/rfp'
import { downloadUrl, useFiles } from './rfps.api'
import { useReprocess, useSuggestExplainer } from './summary.api'
import { useEvidenceSummary } from './compliance.api'

const PARSE_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: 'Queued', tone: 'neutral' },
  processing: { label: 'Processing', tone: 'warning' },
  parsed: { label: 'Processed', tone: 'success' },
  failed: { label: 'Could not read', tone: 'danger' },
  unsupported: { label: 'Not processed', tone: 'warning' },
}

type FileAction = (fileId: string, patch: Record<string, unknown>) => void

/** Emplay "Assets": the RFP's own tender files - the locked main document plus tender / knowledge-base /
 * reference files, with processing status and AI explainer notes. Evidence per requirement is listed at the bottom (Phase 6). */
export function AssetsTab({ rfp }: { rfp: RfpDetail }) {
  const toast = useToast()
  const files = useFiles(rfp.id)
  const reprocess = useReprocess(rfp.id)
  const canManage = rfp.capabilities.canManageFiles
  const [pending, setPending] = useState<File[]>([])
  const [role, setRole] = useState('tender_file')
  const [include, setInclude] = useState(false)
  const [confirmRemove, setConfirmRemove] = useState<RfpFile | null>(null)

  const onError = (e: unknown) => toast.error(e instanceof ApiError ? e.message : 'The change could not be saved.')
  const update: FileAction = (fileId, patch) => files.update.mutate({ fileId, patch }, { onError })
  const childrenOf = (id: string) => rfp.files.filter((f) => f.parentFileId === id)
  const main = rfp.files.find((f) => f.role === 'main' && !f.parentFileId)
  const others = rfp.files.filter((f) => f.role !== 'main' && !f.parentFileId)

  async function upload() {
    try {
      const res = await files.upload.mutateAsync({ files: pending, role, include })
      setPending([])
      if (res.rejectedFiles.length) toast.error(`Rejected: ${res.rejectedFiles.map((r) => `${r.filename} (${r.reason})`).join('; ')}`)
      if (res.files.length) toast.success(`${res.files.length} file(s) added. Processing has started.`)
    } catch (e) {
      onError(e)
    }
  }

  const tree = (f: RfpFile, controls: (f: RfpFile) => ReactNode, locked = false) => (
    <div key={f.id} className="space-y-2">
      <FileRow rfpId={rfp.id} file={f} locked={locked} canManage={canManage} onUpdate={update} controls={controls(f)} />
      {childrenOf(f.id).map((c) => (
        <div key={c.id} className="flex gap-2 pl-6">
          <CornerDownRight className="mt-4 h-4 w-4 shrink-0 text-slate-400" aria-hidden />
          <div className="flex-1">
            <FileRow rfpId={rfp.id} file={c} canManage={canManage} onUpdate={update} controls={controls(c)} unpacked />
          </div>
        </div>
      ))}
    </div>
  )

  const otherControls = (f: RfpFile) =>
    canManage && (
      <div className="flex flex-wrap items-center gap-3">
        <Select aria-label={`Role of ${f.filename}`} className="h-8 w-40 text-xs" value={f.role} onChange={(e) => update(f.id, { role: e.target.value })}>
          {(['tender_file', 'knowledge_base', 'reference_only'] as const).map((r) => (
            <option key={r} value={r}>{FILE_ROLE[r]!.label}</option>
          ))}
        </Select>
        <label className="flex items-center gap-1 text-xs text-ink">
          <input type="checkbox" checked={f.includeInExtraction} onChange={(e) => update(f.id, { includeInExtraction: e.target.checked })} />
          Extract requirements
        </label>
        <label className="flex items-center gap-1 text-xs text-ink">
          <input type="checkbox" checked={!!f.supersededAt} onChange={(e) => update(f.id, { superseded: e.target.checked })} />
          Superseded
        </label>
        <Button variant="ghost" size="sm" aria-label={`Remove ${f.filename}`} onClick={() => setConfirmRemove(f)}>
          <Trash2 className="h-4 w-4 text-danger" />
        </Button>
      </div>
    )

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Main document"
          description="The requirement list is built from this file."
          actions={
            canManage && rfp.files.length > 0 && (
              <Button size="sm" variant="secondary" icon={<RefreshCw className="h-4 w-4" />} loading={reprocess.isPending}
                onClick={() => reprocess.mutate(undefined, { onSuccess: () => toast.success('Documents are being processed again.'), onError })}>
                Reprocess documents
              </Button>
            )
          }
        />
        <CardBody>
          {main ? tree(main, () => null, true) : (
            <EmptyState title="No main document yet" description={canManage ? 'The first file you upload becomes the main document.' : undefined} />
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Tender files" description="Amendments, appendices, clarifications and reference material. Tick a file to include it when requirements are extracted and the summary is generated." />
        <CardBody className="space-y-3">
          {others.length === 0 && <p className="text-sm text-muted">No other files.</p>}
          {others.map((f) => tree(f, otherControls))}
        </CardBody>
      </Card>

      {canManage && (
        <Card>
          <CardHeader title="Add files" />
          <CardBody className="space-y-3">
            <FileDropzone files={pending} onChange={setPending} disabled={files.upload.isPending} />
            <div className="flex flex-wrap items-center gap-3">
              <Select aria-label="Role for new files" className="h-9 w-44" value={role} onChange={(e) => setRole(e.target.value)}>
                {(['tender_file', 'knowledge_base', 'reference_only'] as const).map((r) => (
                  <option key={r} value={r}>{FILE_ROLE[r]!.label}</option>
                ))}
              </Select>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={include} onChange={(e) => setInclude(e.target.checked)} /> Extract requirements from these files
              </label>
              <Button onClick={() => void upload()} loading={files.upload.isPending} disabled={!pending.length}>
                Upload {pending.length ? `(${pending.length})` : ''}
              </Button>
            </div>
          </CardBody>
        </Card>
      )}

      {confirmRemove && (
        <Modal
          open
          onOpenChange={(o) => !o && setConfirmRemove(null)}
          title="Remove file?"
          description={`"${confirmRemove.filename}" will be removed from this RFP. The removal is recorded in the audit log.`}
          footer={
            <>
              <Button variant="secondary" onClick={() => setConfirmRemove(null)}>Cancel</Button>
              <Button variant="danger" loading={files.remove.isPending}
                onClick={() => files.remove.mutate(confirmRemove.id, { onSuccess: () => { toast.success('File removed.'); setConfirmRemove(null) }, onError })}>
                Remove
              </Button>
            </>
          }
        >
          <p className="text-sm text-muted">This cannot be undone from the user interface.</p>
        </Modal>
      )}

      <EvidencePanel rfpId={rfp.id} />
    </div>
  )
}

/** Evidence per requirement (Phase 6): linked library items and uploaded files, and what is still missing. */
function EvidencePanel({ rfpId }: { rfpId: string }) {
  const summary = useEvidenceSummary(rfpId)
  return (
    <Card>
      <CardHeader
        title="Evidence"
        description="Datasheets, certificates and library content linked to requirements. Add evidence from each requirement's page."
        actions={summary.data && summary.data.missing > 0 ? <Badge tone="warning">{summary.data.missing} missing</Badge> : undefined}
      />
      <CardBody>
        {summary.isPending ? (
          <Spinner className="text-brand" />
        ) : summary.isError ? (
          <ErrorState error={summary.error} />
        ) : summary.data.rows.length === 0 ? (
          <EmptyState title="No evidence yet" description="Requirements that ask for documents (upload format or evidence type) appear here automatically." />
        ) : (
          <table className="w-full text-left text-sm" aria-label="Evidence by requirement">
            <thead className="border-b border-border text-xs tracking-wide text-slate-600 uppercase">
              <tr><th className="px-2 py-2">§</th><th className="px-2 py-2">Requirement</th><th className="px-2 py-2">Evidence</th></tr>
            </thead>
            <tbody>
              {summary.data.rows.map((r) => (
                <tr key={r.sectionId} className="border-b border-border align-top">
                  <td className="px-2 py-2 font-mono text-xs">{r.path}</td>
                  <td className="px-2 py-2">
                    <Link to="/rfps/$rfpId/sections/$sectionId" params={{ rfpId, sectionId: r.sectionId }} className="font-medium text-primary hover:underline">{r.name}</Link>
                    {r.required && <Badge className="ml-2" tone={r.count ? 'neutral' : 'warning'}>{r.count ? 'Required' : 'Required · missing'}</Badge>}
                  </td>
                  <td className="px-2 py-2 text-xs">
                    {r.items.length ? r.items.map((e) => e.name).join(', ') : <span className="text-muted">None</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </CardBody>
    </Card>
  )
}

function fileWarnings(f: RfpFile): string[] {
  const flags = (f.flags ?? {}) as Record<string, unknown>
  const out: string[] = []
  const hidden = flags.hiddenSheets as string[] | undefined
  if (hidden?.length) out.push(`Hidden sheets not read (may contain other projects' data): ${hidden.join(', ')}`)
  const noText = flags.pagesWithoutText as number[] | undefined
  if (noText?.length) {
    out.push(flags.ocrUnavailable
      ? `${noText.length} scanned page(s) without text: OCR is not available on this server`
      : `${noText.length} scanned page(s); ${f.ocrPages} read with OCR`)
  }
  const skipped = flags.skippedMembers as { name: string; reason: string }[] | undefined
  if (skipped?.length) out.push(`Not unpacked: ${skipped.map((s) => `${s.name} (${s.reason})`).join('; ')}`)
  if (flags.noText) out.push('No readable text was found.')
  if (flags.convertedFrom) out.push(`Converted from legacy .${String(flags.convertedFrom)} format`)
  if (flags.pagesTruncatedFrom) out.push(`Only the first pages were read (document has ${String(flags.pagesTruncatedFrom)})`)
  return out
}

function FileRow({ rfpId, file, locked, unpacked, controls, canManage, onUpdate }: {
  rfpId: string
  file: RfpFile
  locked?: boolean
  unpacked?: boolean
  controls?: ReactNode
  canManage: boolean
  onUpdate: FileAction
}) {
  const scan = SCAN_STATUS[file.scanStatus] ?? { label: file.scanStatus, tone: 'neutral' as const }
  const parse = PARSE_STATUS[file.parseStatus] ?? { label: file.parseStatus, tone: 'neutral' as const }
  const warnings = fileWarnings(file)
  return (
    <div className="rounded-md border border-border p-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="flex min-w-0 flex-1 items-start gap-3">
          <FileText className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="truncate font-medium text-ink" title={file.filename}>{file.filename}</span>
              <Badge>{file.fileType.toUpperCase()}</Badge>
              <Badge tone={scan.tone}>{scan.label}</Badge>
              <Badge tone={parse.tone}>{parse.label}</Badge>
              {locked && <Badge tone="info"><Lock className="mr-1 h-3 w-3" aria-hidden /> Main (locked)</Badge>}
              {unpacked && <Badge tone="neutral">Unpacked</Badge>}
              {file.supersededAt && <Badge tone="warning">Superseded</Badge>}
            </div>
            <div className="mt-0.5 text-xs text-muted">
              {formatBytes(file.sizeBytes)}
              {file.pageCount ? ` · ${file.pageCount} page${file.pageCount === 1 ? '' : 's'}` : ''} · Added {formatDate(file.createdAt)}
              {file.uploadedByName ? ` by ${file.uploadedByName}` : ''}
            </div>
            {file.parseError && <div className="mt-1 text-xs text-danger">{file.parseError}</div>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {controls}
          {file.downloadable ? (
            <a href={downloadUrl(rfpId, file.id)} className="inline-flex h-8 items-center gap-1 rounded-md px-2 text-sm text-primary hover:bg-slate-100" aria-label={`Download ${file.filename}`}>
              <Download className="h-4 w-4" /> Download
            </a>
          ) : (
            <span className="text-xs text-muted">Not downloadable</span>
          )}
        </div>
      </div>
      {warnings.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-xs text-amber-800">
          {warnings.map((w) => (
            <li key={w} className="flex items-start gap-1"><AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" aria-hidden />{w}</li>
          ))}
        </ul>
      )}
      <Explainer rfpId={rfpId} file={file} canManage={canManage} onUpdate={onUpdate} />
    </div>
  )
}

function Explainer({ rfpId, file, canManage, onUpdate }: { rfpId: string; file: RfpFile; canManage: boolean; onUpdate: FileAction }) {
  const toast = useToast()
  const suggest = useSuggestExplainer(rfpId)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(file.explainer ?? '')
  if (file.parseStatus !== 'parsed') return null
  if (editing) {
    return (
      <div className="mt-2 space-y-2">
        <textarea aria-label={`Note for ${file.filename}`} rows={2} maxLength={2000} value={draft} onChange={(e) => setDraft(e.target.value)}
          className="block w-full rounded-md border border-border px-3 py-2 text-sm focus:border-brand focus:ring-2 focus:ring-brand/30 focus:outline-none" />
        <div className="flex gap-2">
          <Button size="sm" onClick={() => { onUpdate(file.id, { explainer: draft }); setEditing(false) }}>Save note</Button>
          <Button size="sm" variant="secondary" onClick={() => { setDraft(file.explainer ?? ''); setEditing(false) }}>Cancel</Button>
        </div>
      </div>
    )
  }
  if (!file.explainer) {
    return canManage ? (
      <div className="mt-2 flex gap-2">
        <Button size="sm" variant="ghost" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setEditing(true)}>Add a note</Button>
        <Button size="sm" variant="ghost" icon={<Sparkles className="h-3.5 w-3.5" />} loading={suggest.isPending}
          onClick={() => suggest.mutate(file.id, { onError: (e) => toast.error(e instanceof ApiError ? e.message : 'No suggestion available.') })}>
          Suggest a note
        </Button>
      </div>
    ) : null
  }
  const aiDraft = file.explainerSource === 'ai' && !file.explainerConfirmed
  return (
    <div className="mt-2 rounded-md bg-slate-50 px-3 py-2 text-sm text-ink">
      <div className="flex items-start gap-2">
        {file.explainerSource === 'ai' && <Bot className="mt-0.5 h-4 w-4 shrink-0 text-muted" aria-label="AI-written" />}
        <p className="flex-1">{file.explainer}</p>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
        {aiDraft ? <Badge tone="warning">AI draft</Badge> : file.explainerConfirmed ? <Badge tone="success">Confirmed</Badge> : null}
        {canManage && aiDraft && (
          <Button size="sm" variant="ghost" icon={<Check className="h-3.5 w-3.5" />} onClick={() => onUpdate(file.id, { confirmExplainer: true })}>Confirm</Button>
        )}
        {canManage && <Button size="sm" variant="ghost" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => { setDraft(file.explainer ?? ''); setEditing(true) }}>Edit</Button>}
      </div>
    </div>
  )
}
