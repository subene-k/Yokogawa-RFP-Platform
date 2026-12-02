import { BookOpen, ChevronLeft, ChevronRight, FolderUp, Search, Share2, Upload } from 'lucide-react'
import { useMemo, useState } from 'react'

import { ApiError } from '@/api/client'
import type { LibraryItem, LibraryItemDetail, LibrarySearchHit, LibraryUploadResult } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, PageHeader } from '@/components/ui/Card'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime } from '@/lib/cn'
import { formatBytes } from '@/lib/rfp'
import { useProposalTypes } from '@/pages/rfps/rfps.api'
import {
  APPROVAL_LABEL,
  INDEX_LABEL,
  useLibraryAction,
  useLibraryItem,
  useLibraryFolders,
  useLibraryItems,
  useLibraryPage,
  useLibrarySearch,
  useLibraryUpload,
  useTaxonomy,
  type LibraryFilters,
} from './library.api'

const errText = (e: unknown) => (e instanceof ApiError ? e.message : 'The change could not be saved.')
const approvalTone = (a: string) => (a === 'approved' ? 'success' : a === 'outdated' ? 'warning' : 'neutral')

/** Content Library (Emplay M12): RSBM / DES content plus SHARED items, used as the only source for AI drafts. */
export function ContentLibraryPage() {
  const { me, can } = useAuth()
  const [filters, setFilters] = useState<LibraryFilters>({ q: '', domain: '', approval: '', tag: '', proposalType: '', folder: '', includeArchived: false, page: 1 })
  const [uploading, setUploading] = useState(false)
  const [openId, setOpenId] = useState<string | null>(null)
  const [mode, setMode] = useState<'browse' | 'search'>('browse')
  const items = useLibraryItems(filters)
  const taxonomy = useTaxonomy()
  const contentTypes = taxonomy.data?.find((d) => d.key === 'content_type')?.values ?? []
  const types = useProposalTypes()
  const folders = useLibraryFolders()
  const set = (p: Partial<LibraryFilters>) => setFilters({ ...filters, page: 1, ...p })

  return (
    <>
      <PageHeader
        title="Content Library"
        description="Approved content from your business domains (and content shared across domains) is the only source the AI may use for drafts."
        actions={
          <Button icon={<Upload className="h-4 w-4" />} onClick={() => setUploading(true)} disabled={!me?.domains.length}>
            Add to library
          </Button>
        }
      />
      <div role="tablist" aria-label="Library view" className="mb-4 inline-flex rounded-md border border-border p-0.5">
        {(['browse', 'search'] as const).map((m) => (
          <button key={m} role="tab" aria-selected={mode === m} type="button" onClick={() => setMode(m)}
            className={`rounded px-3 py-1 text-sm ${mode === m ? 'bg-primary text-white' : 'text-ink hover:bg-slate-50'}`}>
            {m === 'browse' ? 'Browse' : 'Search content'}
          </button>
        ))}
      </div>
      {mode === 'search' ? (
        <SearchPanel onOpen={setOpenId} />
      ) : (
        <Card>
          <CardBody className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute top-2 left-2 h-4 w-4 text-slate-400" aria-hidden />
                <Input aria-label="Search by name" placeholder="Search by name or folder" className="h-8 w-56 pl-8" value={filters.q} onChange={(e) => set({ q: e.target.value })} />
              </div>
              <Select aria-label="Filter by domain" className="h-8 w-36" value={filters.domain} onChange={(e) => set({ domain: e.target.value })}>
                <option value="">All domains</option>
                {(me?.domains ?? []).map((d) => <option key={d.code} value={d.code}>{d.code}</option>)}
                <option value="SHARED">Shared</option>
              </Select>
              <Select aria-label="Filter by status" className="h-8 w-36" value={filters.approval} onChange={(e) => set({ approval: e.target.value })}>
                <option value="">All statuses</option>
                {Object.entries(APPROVAL_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </Select>
              <Select aria-label="Filter by content type" className="h-8 w-48" value={filters.tag} onChange={(e) => set({ tag: e.target.value })}>
                <option value="">All content types</option>
                {contentTypes.map((v) => <option key={v.id} value={v.id}>{v.value}</option>)}
              </Select>
              <Select aria-label="Filter by proposal type" className="h-8 w-44" value={filters.proposalType} onChange={(e) => set({ proposalType: e.target.value })}>
                <option value="">All proposal types</option>
                {(types.data ?? []).map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}
              </Select>
              <Select aria-label="Filter by folder" className="h-8 w-64" value={filters.folder} onChange={(e) => set({ folder: e.target.value })}>
                <option value="">All folders</option>
                {(folders.data ?? []).map((f) => {
                  const depth = f.path.split('/').length - 1
                  return <option key={f.path} value={f.path}>{`${'\u00a0\u00a0'.repeat(depth)}${f.path.split('/').pop()} (${f.count})`}</option>
                })}
              </Select>
              <label className="flex items-center gap-1.5 text-sm text-muted">
                <input type="checkbox" checked={filters.includeArchived} onChange={(e) => set({ includeArchived: e.target.checked })} /> Show archived
              </label>
            </div>
            {items.isPending ? (
              <div className="p-8 text-center"><Spinner className="text-brand" /></div>
            ) : items.isError ? (
              <ErrorState error={items.error} onRetry={() => void items.refetch()} />
            ) : items.data.items.length === 0 ? (
              <EmptyState icon={<BookOpen className="h-10 w-10" aria-hidden />} title="No library content yet" description="Add brochures, specifications, certificates and past answers. Only approved content is used for AI drafts." />
            ) : (
              <ItemsTable items={items.data.items} onOpen={setOpenId} />
            )}
            {items.data && items.data.total > 50 && (
              <div className="flex items-center justify-end gap-2 text-sm">
                <Button size="sm" variant="secondary" disabled={filters.page <= 1} onClick={() => setFilters({ ...filters, page: filters.page - 1 })} aria-label="Previous page"><ChevronLeft className="h-4 w-4" /></Button>
                <span>Page {filters.page} of {Math.ceil(items.data.total / 50)}</span>
                <Button size="sm" variant="secondary" disabled={filters.page * 50 >= items.data.total} onClick={() => setFilters({ ...filters, page: filters.page + 1 })} aria-label="Next page"><ChevronRight className="h-4 w-4" /></Button>
              </div>
            )}
          </CardBody>
        </Card>
      )}
      {uploading && <UploadModal canApprove={can('manage_library')} onClose={() => setUploading(false)} />}
      {openId && <ItemModal id={openId} onClose={() => setOpenId(null)} />}
    </>
  )
}

function ItemsTable({ items, onOpen }: { items: LibraryItem[]; onOpen: (id: string) => void }) {
  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <table className="w-full min-w-[900px] text-sm" aria-label="Library items">
        <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase">
          <tr>
            <th className="px-3 py-2">Name</th><th className="px-3 py-2">Domain</th><th className="px-3 py-2">Content type</th>
            <th className="px-3 py-2">Proposal types</th><th className="px-3 py-2">Status</th><th className="px-3 py-2">Version</th><th className="px-3 py-2">Added</th>
          </tr>
        </thead>
        <tbody>
          {items.map((i) => (
            <tr key={i.id} data-testid="library-row" onClick={() => onOpen(i.id)} className={`cursor-pointer border-t border-border hover:bg-slate-50 ${i.archived ? 'opacity-60' : ''}`}>
              <td className="px-3 py-2">
                <div className="font-medium text-ink">{i.name}</div>
                <div className="text-xs text-muted">{[i.folder, i.kind === 'answer' ? 'Published answer' : i.filename].filter(Boolean).join(' · ')}</div>
              </td>
              <td className="px-3 py-2"><span className="inline-flex gap-1"><Badge tone="brand">{i.domainCode}</Badge>{i.isShared && <Badge tone="info">Shared</Badge>}</span></td>
              <td className="px-3 py-2">{i.tags.find((t) => t.dimension === 'content_type')?.value ?? '—'}</td>
              <td className="px-3 py-2">{i.proposalTypes.length ? i.proposalTypes.map((t) => t.name).join(', ') : <span className="text-muted">All of the domain</span>}</td>
              <td className="px-3 py-2">
                <span className="inline-flex flex-wrap gap-1">
                  <Badge tone={approvalTone(i.approval)}>{APPROVAL_LABEL[i.approval]}</Badge>
                  {i.indexStatus !== 'indexed' && <Badge tone={i.indexStatus === 'failed' ? 'danger' : 'info'}>{INDEX_LABEL[i.indexStatus]}</Badge>}
                  {i.archived && <Badge tone="warning">Archived</Badge>}
                </span>
              </td>
              <td className="px-3 py-2">v{i.versionNo}</td>
              <td className="px-3 py-2 text-xs text-muted">{formatDateTime(i.createdAt)}{i.createdBy ? ` · ${i.createdBy.displayName}` : ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function SearchPanel({ onOpen }: { onOpen: (id: string) => void }) {
  const search = useLibrarySearch()
  const [q, setQ] = useState('')
  const [approvedOnly, setApprovedOnly] = useState(false)
  const run = () => q.trim().length >= 2 && search.mutate({ query: q.trim(), approvedOnly })
  return (
    <Card>
      <CardBody className="space-y-4">
        <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); run() }}>
          <Input aria-label="Search library content" placeholder="e.g. overfill protection SIL rating" className="h-9 w-96" value={q} onChange={(e) => setQ(e.target.value)} />
          <Button type="submit" size="sm" icon={<Search className="h-4 w-4" />} loading={search.isPending}>Search</Button>
          <label className="flex items-center gap-1.5 text-sm text-muted"><input type="checkbox" checked={approvedOnly} onChange={(e) => setApprovedOnly(e.target.checked)} /> Approved only (what drafts use)</label>
        </form>
        {search.isError && <ErrorState error={search.error} />}
        {search.data && (search.data.length === 0 ? <p className="text-sm text-muted">No matching passages.</p> : (
          <ul className="space-y-3" aria-label="Search results">
            {search.data.map((h: LibrarySearchHit) => (
              <li key={h.chunkId} className="rounded-md border border-border p-3">
                <button type="button" className="text-sm font-semibold text-primary hover:underline" onClick={() => onOpen(h.itemId)}>{h.itemName}</button>
                <span className="ml-2 text-xs text-muted">{h.pageFrom ? `p.${h.pageFrom}` : ''} · {h.domainCode}{h.isShared ? ' · shared' : ''}</span>
                <p className="mt-1 line-clamp-4 text-sm whitespace-pre-wrap text-ink">{h.snippet}</p>
              </li>
            ))}
          </ul>
        ))}
      </CardBody>
    </Card>
  )
}

function UploadModal({ canApprove, onClose }: { canApprove: boolean; onClose: () => void }) {
  const toast = useToast()
  const { me } = useAuth()
  const upload = useLibraryUpload()
  const types = useProposalTypes()
  const [domain, setDomain] = useState(me?.domains[0]?.code ?? '')
  const [typeCodes, setTypeCodes] = useState<string[]>([])
  const [folder, setFolder] = useState('')
  const [notes, setNotes] = useState('')
  const [approve, setApprove] = useState(false)
  const [files, setFiles] = useState<File[]>([])
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null)
  const [outcome, setOutcome] = useState<LibraryUploadResult | null>(null)
  const domainTypes = (types.data ?? []).filter((t) => t.domainCode === domain && t.isActive)
  const relPaths = files.map((f) => (f as File & { webkitRelativePath?: string }).webkitRelativePath || '')
  return (
    <Modal
      open
      size="lg"
      onOpenChange={(o) => !o && onClose()}
      title="Add to library"
      description="Files are virus-scanned, read (with OCR for scans), split into passages, embedded with the self-hosted bge-m3 model and tagged by AI from the vocabulary. ZIP archives and folders keep their structure."
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={upload.isPending}>{outcome ? 'Close' : 'Cancel'}</Button>
          {!outcome && (
          <Button
            disabled={!files.length || !domain}
            loading={upload.isPending}
            onClick={() =>
              upload.mutate(
                {
                  entries: files.map((f, i) => ({ file: f, relativePath: relPaths[i] ?? '' })),
                  meta: { domain, proposalTypes: typeCodes, folder: folder || null, notes: notes || null, approve },
                  onProgress: (done, total) => setProgress({ done, total }),
                },
                {
                  onSuccess: (r) => {
                    toast.success(`${r.items.length} item(s) added.${r.rejected.length ? ` ${r.rejected.length} not added.` : ''}`)
                    if (r.rejected.length) setOutcome(r)
                    else onClose()
                  },
                  onError: (e) => toast.error(errText(e)),
                },
              )
            }
          >
            Upload
          </Button>
          )}
        </>
      }
    >
      <div className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Business domain" required>
            {(id) => (
              <Select id={id} value={domain} onChange={(e) => { setDomain(e.target.value); setTypeCodes([]) }}>
                {(me?.domains ?? []).map((d) => <option key={d.code} value={d.code}>{d.code}</option>)}
              </Select>
            )}
          </Field>
          <Field label="Folder (optional)">{(id) => <Input id={id} value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="e.g. Brochures/2026" />}</Field>
        </div>
        <fieldset>
          <legend className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">Proposal types (leave empty if it applies to the whole domain)</legend>
          <div className="flex flex-wrap gap-3">
            {domainTypes.map((t) => (
              <label key={t.code} className="flex items-center gap-1.5 text-sm">
                <input type="checkbox" checked={typeCodes.includes(t.code)} onChange={(e) => setTypeCodes(e.target.checked ? [...typeCodes, t.code] : typeCodes.filter((c) => c !== t.code))} />
                {t.name}
              </label>
            ))}
          </div>
        </fieldset>
        <Field label="Notes">{(id) => <Input id={id} value={notes} onChange={(e) => setNotes(e.target.value)} />}</Field>
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-border px-3 py-2 text-sm hover:bg-slate-50">
            <Upload className="h-4 w-4" /> Choose files
            <input type="file" multiple className="sr-only" aria-label="Library files" onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
          </label>
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-border px-3 py-2 text-sm hover:bg-slate-50">
            <FolderUp className="h-4 w-4" /> Choose a folder
            <input type="file" multiple className="sr-only" aria-label="Library folder" {...{ webkitdirectory: '' }} onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
          </label>
          <span className="text-sm text-muted">{files.length ? `${files.length} file(s), ${formatBytes(files.reduce((n, f) => n + f.size, 0))}` : 'PDF, Word, Excel, PowerPoint, text, e-mail (.msg/.eml), web page, image (OCR) or ZIP'}</span>
        </div>
        {canApprove && (
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={approve} onChange={(e) => setApprove(e.target.checked)} /> Approve now (usable for AI drafts once indexed)</label>
        )}
        {upload.isPending && progress && progress.total > 1 && (
          <p className="text-sm text-muted" role="status">Uploading batch {Math.min(progress.done + 1, progress.total)} of {progress.total}…</p>
        )}
        {outcome && (
          <div role="region" aria-label="Files not added" className="max-h-56 overflow-auto rounded-md border border-border p-2 text-sm">
            <p className="mb-1 font-medium">{outcome.items.length} item(s) added; {outcome.rejected.length} not added:</p>
            <ul className="space-y-0.5">
              {outcome.rejected.map((r, i) => <li key={i}><span className="font-medium">{r.filename}</span> — <span className="text-muted">{r.reason}</span></li>)}
            </ul>
          </div>
        )}
      </div>
    </Modal>
  )
}

function ItemModal({ id, onClose }: { id: string; onClose: () => void }) {
  const item = useLibraryItem(id)
  return (
    <Modal open size="lg" onOpenChange={(o) => !o && onClose()} title={item.data?.name ?? 'Library item'} footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      {item.isPending ? <div className="py-8 text-center"><Spinner className="text-brand" /></div> : item.isError ? <ErrorState error={item.error} /> : <ItemDetail d={item.data} />}
    </Modal>
  )
}

function ItemDetail({ d }: { d: LibraryItemDetail }) {
  const toast = useToast()
  const act = useLibraryAction(d.id)
  const taxonomy = useTaxonomy()
  const types = useProposalTypes()
  const [page, setPage] = useState(1)
  const preview = useLibraryPage(d.pageCount ? d.id : null, page)
  const [shareReason, setShareReason] = useState('')
  const caps = d.capabilities
  const run = (a: Parameters<typeof act.mutate>[0], ok: string) => act.mutate(a, { onSuccess: () => toast.success(ok), onError: (e) => toast.error(errText(e)) })
  const current = useMemo(() => Object.fromEntries(d.tags.map((t) => [t.dimension, t.id])), [d.tags])
  const domainTypes = (types.data ?? []).filter((t) => t.domainCode === d.domainCode)

  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap gap-1.5">
        <Badge tone="brand">{d.domainCode}</Badge>
        {d.isShared && <Badge tone="info">Shared</Badge>}
        <Badge tone={approvalTone(d.approval)}>{APPROVAL_LABEL[d.approval]}</Badge>
        <Badge tone={d.indexStatus === 'failed' ? 'danger' : d.indexStatus === 'indexed' ? 'success' : 'info'}>{INDEX_LABEL[d.indexStatus]}</Badge>
        <Badge tone="neutral">v{d.versionNo}</Badge>
        {d.archived && <Badge tone="warning">Archived</Badge>}
      </div>
      {d.indexError && <p role="alert" className="text-red-700">{d.indexError}</p>}
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
        <div><dt className="text-muted">File</dt><dd>{d.filename ?? (d.kind === 'answer' ? 'Published answer' : '—')}{d.sizeBytes ? ` (${formatBytes(d.sizeBytes)})` : ''}</dd></div>
        <div><dt className="text-muted">Folder</dt><dd>{d.folder ?? '—'}</dd></div>
        <div><dt className="text-muted">Pages / passages</dt><dd>{d.pageCount ?? 0} / {d.chunkCount}{d.ocrPages ? ` (${d.ocrPages} OCR)` : ''}</dd></div>
        <div><dt className="text-muted">Embedding model</dt><dd>{d.embeddingModel ?? '—'}</dd></div>
        <div><dt className="text-muted">Added</dt><dd>{formatDateTime(d.createdAt)} · {d.createdBy?.displayName}</dd></div>
        <div><dt className="text-muted">Approved</dt><dd>{d.approvedAt ? `${formatDateTime(d.approvedAt)} · ${d.approvedBy?.displayName ?? ''}` : '—'}</dd></div>
      </dl>
      {d.isShared && d.sharedReason && <p className="text-xs text-muted">Shared: {d.sharedReason}</p>}

      <div className="flex flex-wrap gap-2">
        {caps.canApprove && d.approval !== 'approved' && <Button size="sm" disabled={d.indexStatus !== 'indexed'} onClick={() => run({ kind: 'update', body: { approval: 'approved' } }, 'Approved for AI drafting.')}>Approve</Button>}
        {caps.canApprove && d.approval === 'approved' && <Button size="sm" variant="secondary" onClick={() => run({ kind: 'update', body: { approval: 'outdated' } }, 'Marked as outdated.')}>Mark as outdated</Button>}
        {caps.canApprove && <Button size="sm" variant="secondary" onClick={() => run({ kind: 'retag' }, 'Re-tagging started.')}>Re-tag with AI</Button>}
        {caps.canApprove && <Button size="sm" variant="secondary" onClick={() => run({ kind: 'reindex' }, 'Re-indexing started.')}>Re-index</Button>}
        {caps.canEdit && d.kind === 'document' && !d.superseded && (
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-border px-3 py-1 text-sm hover:bg-slate-50">
            <Upload className="h-4 w-4" /> New version
            <input type="file" className="sr-only" aria-label="New version file" onChange={(e) => { const f = e.target.files?.[0]; if (f) run({ kind: 'version', file: f }, 'New version uploaded.') }} />
          </label>
        )}
        {caps.canArchive && (d.archived
          ? <Button size="sm" variant="secondary" onClick={() => run({ kind: 'restore' }, 'Restored.')}>Restore</Button>
          : <Button size="sm" variant="ghost" onClick={() => run({ kind: 'archive' }, 'Archived.')}>Archive</Button>)}
        {d.filename && <a className="inline-flex items-center rounded-md px-3 py-1 text-sm text-primary hover:underline" href={`/api/v1/library/items/${d.id}/download`}>Download</a>}
      </div>

      {caps.canShare && (
        <div className="flex flex-wrap items-end gap-2 rounded-md border border-border p-3">
          <Field label={d.isShared ? 'Stop sharing — reason' : 'Share with all domains — reason'}>{(fid) => <Input id={fid} value={shareReason} onChange={(e) => setShareReason(e.target.value)} className="w-80" />}</Field>
          <Button size="sm" variant="secondary" icon={<Share2 className="h-4 w-4" />} disabled={!shareReason.trim()} onClick={() => run({ kind: 'share', shared: !d.isShared, reason: shareReason }, d.isShared ? 'No longer shared.' : 'Shared with all domains.')}>
            {d.isShared ? 'Stop sharing' : 'Share'}
          </Button>
        </div>
      )}

      <div>
        <h3 className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">Tags</h3>
        <div className="grid gap-2 sm:grid-cols-2">
          {(taxonomy.data ?? []).map((dim) => (
            <Field key={dim.key} label={dim.label}>
              {(fid) => (
                <Select
                  id={fid}
                  disabled={!caps.canEdit}
                  value={current[dim.key] ?? ''}
                  onChange={(e) => {
                    const next = { ...current, [dim.key]: e.target.value }
                    run({ kind: 'update', body: { tagValueIds: Object.values(next).filter(Boolean) } }, 'Tags saved.')
                  }}
                >
                  <option value="">—</option>
                  {dim.values.filter((v) => !v.domainCode || v.domainCode === d.domainCode).map((v) => <option key={v.id} value={v.id}>{v.value}</option>)}
                </Select>
              )}
            </Field>
          ))}
        </div>
        {d.tags.some((t) => t.source === 'ai') && <p className="mt-1 text-xs text-muted">Some tags were suggested by AI; change any value to confirm it.</p>}
      </div>

      <fieldset>
        <legend className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">Proposal types</legend>
        <div className="flex flex-wrap gap-3">
          {domainTypes.map((t) => {
            const on = d.proposalTypes.some((x) => x.code === t.code)
            return (
              <label key={t.code} className="flex items-center gap-1.5">
                <input type="checkbox" disabled={!caps.canEdit} checked={on}
                  onChange={() => run({ kind: 'update', body: { proposalTypes: on ? d.proposalTypes.filter((x) => x.code !== t.code).map((x) => x.code) : [...d.proposalTypes.map((x) => x.code), t.code] } }, 'Proposal types saved.')} />
                {t.name}
              </label>
            )
          })}
        </div>
        {!d.proposalTypes.length && <p className="text-xs text-muted">No type: used for every RFP of the {d.domainCode} domain.</p>}
      </fieldset>

      {d.versions.length > 1 && (
        <div>
          <h3 className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">Versions</h3>
          <ul className="text-xs">{d.versions.map((v) => <li key={v.id}>v{v.versionNo} · {formatDateTime(v.createdAt)}{v.current ? ' (current)' : ''}</li>)}</ul>
        </div>
      )}

      {d.pageCount ? (
        <div>
          <div className="mb-1 flex items-center justify-between">
            <h3 className="text-xs font-semibold tracking-wide text-slate-600 uppercase">Preview — page {page} of {d.pageCount}</h3>
            <span className="flex gap-1">
              <Button size="sm" variant="secondary" aria-label="Previous preview page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft className="h-4 w-4" /></Button>
              <Button size="sm" variant="secondary" aria-label="Next preview page" disabled={page >= (d.pageCount ?? 1)} onClick={() => setPage(page + 1)}><ChevronRight className="h-4 w-4" /></Button>
            </span>
          </div>
          <pre className="max-h-64 overflow-auto rounded-md bg-slate-50 p-3 font-sans text-xs whitespace-pre-wrap" data-testid="library-preview">{preview.data?.text ?? (preview.isPending ? 'Loading…' : '')}</pre>
        </div>
      ) : null}
    </div>
  )
}
