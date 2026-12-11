import { useNavigate } from '@tanstack/react-router'
import { AlertTriangle, Bot, ChevronDown, ChevronRight, ListChecks, Plus, RefreshCw, Search, Sparkles, UserPlus } from 'lucide-react'
import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { ApiError } from '@/api/client'
import type { MasterCatalog, RfpDetail, SectionItem, SectionList } from '@/api/types'
import { SourceViewerProvider } from '@/components/rfp/Citations'
import { Avatar, Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody } from '@/components/ui/Card'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState, errorMessage } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime, initials } from '@/lib/cn'
import { formatDate } from '@/lib/rfp'
import { useMasterCatalog, useOutline, useSetMasterCode } from '@/pages/outline/outline.api'
import {
  extractionBusy,
  LEVEL_LABEL,
  ROLE_LABEL,
  SECTION_TYPES,
  STATUS_LABEL,
  STATUS_TONE,
  typeLabel,
  useBulkAssign,
  useCreateSection,
  useExtract,
  useFindingAction,
  useFindings,
  useSections,
  useSnapshotAction,
  type AssigneeRole,
  type SectionFilters,
} from './requirements.api'
import { groupIds, selectableLeaves, sortedAssignees, visibleRows } from './requirementsTree'
import { useBulkDraft, useBulkDraftAction } from '@/pages/library/library.api'
import { useAssignableUsers } from './rfps.api'

const PRESETS: { key: SectionFilters['preset']; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'my_open', label: 'My open' },
  { key: 'submitted', label: 'Submitted' },
  { key: 'approved', label: 'Approved' },
]

const onErr = (toast: ReturnType<typeof useToast>) => (e: unknown) =>
  toast.error(e instanceof ApiError ? e.message : 'The change could not be saved.')

/** Emplay Requirements tab: the RFP's section tree with status, assignees and target dates. */
export function RequirementsTab({ rfp }: { rfp: RfpDetail }) {
  const [filters, setFilters] = useState<SectionFilters>({ preset: 'all', type: '', status: '', q: '' })
  const sections = useSections(rfp.id, filters, rfp.files.length > 0 && (rfp.status === 'new' || rfp.status === 'extracting'))

  return (
    <SourceViewerProvider rfpId={rfp.id}>
      {sections.isPending ? (
        <Card><div className="p-10 text-center"><Spinner className="text-brand" /></div></Card>
      ) : sections.isError ? (
        <Card><ErrorState error={sections.error} onRetry={() => void sections.refetch()} /></Card>
      ) : (
        <SectionsView rfp={rfp} data={sections.data} filters={filters} setFilters={setFilters} fetching={sections.isFetching} />
      )}
    </SourceViewerProvider>
  )
}

function SectionsView({
  rfp,
  data,
  filters,
  setFilters,
  fetching,
}: {
  rfp: RfpDetail
  data: SectionList
  filters: SectionFilters
  setFilters: (f: SectionFilters) => void
  fetching: boolean
}) {
  const navigate = useNavigate()
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set())
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [adding, setAdding] = useState(false)
  const [bulk, setBulk] = useState(false)
  const [reextract, setReextract] = useState(false)
  const [findingsOpen, setFindingsOpen] = useState(false)
  const [codeFilter, setCodeFilter] = useState('')
  const outline = useOutline(rfp.id)
  const catalog = useMasterCatalog(outline.data?.catalogId)
  const codes = catalog.data?.codes ?? null
  const canCode = !!outline.data?.canEdit
  const tree = useMemo(() => visibleRows(data.items, collapsed), [data.items, collapsed])
  const rows = useMemo(
    () =>
      !codeFilter
        ? tree
        : data.items.filter(
            (r) => r.nodeKind !== 'group' && (codeFilter === '__held' ? !r.masterCode || r.masterCode === 'U1' || r.masterCode === 'U2' : (r.masterCode ?? '').split('.')[0] === codeFilter),
          ),
    [tree, data.items, codeFilter],
  )
  const leaves = selectableLeaves(data.items, selected)
  const s = data.stats
  const ex = data.extraction
  const filtering = filters.preset !== 'all' || !!filters.type || !!filters.status || !!filters.q
  const pendingCount = data.items.filter(
    (i) => i.nodeKind === 'leaf' && (i.nodeRole === 'requirement' || i.nodeRole === 'evaluation_criteria') && (i.status === 'pending' || i.status === 'failed'),
  ).length

  // Stable callbacks so memoised rows re-render only when their own data changes.
  const toggle = useCallback(
    (id: string) =>
      setCollapsed((c) => {
        const n = new Set(c)
        if (n.has(id)) n.delete(id)
        else n.add(id)
        return n
      }),
    [],
  )
  const select = useCallback(
    (id: string, on: boolean) =>
      setSelected((c) => {
        const n = new Set(c)
        if (on) n.add(id)
        else n.delete(id)
        return n
      }),
    [],
  )
  const open = useCallback(
    (item: SectionItem) => void navigate({ to: '/rfps/$rfpId/sections/$sectionId', params: { rfpId: rfp.id, sectionId: item.id } }),
    [navigate, rfp.id],
  )

  return (
    <div className="space-y-4">
      <ExtractionBanner rfp={rfp} data={data} />
      {ex.openFindings > 0 && !extractionBusy(ex) && <CompletenessBanner count={ex.openFindings} onShow={() => setFindingsOpen(true)} />}
      {ex.snapshot && data.canManage && <SnapshotBanner rfp={rfp} snapshot={ex.snapshot} />}
      <BulkDraftBar rfpId={rfp.id} canManage={data.canManage} />

      <Card>
        <CardBody className="space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-ink">RFP Sections</h2>
              <p className="text-sm text-muted">
                {s.sections} sections · {s.requirements} requirements · click any row to open it
              </p>
              <div className="mt-2 flex flex-wrap gap-2 text-xs" aria-label="Progress">
                <Badge tone="info">Requirements {s.requirementsDrafted} / {s.requirements}</Badge>
                <Badge tone="neutral">Instructions {s.instructionsConfirmed} / {s.instructions}</Badge>
                <Badge tone="success">Approved {s.requirementsApproved}</Badge>
                <Badge tone="brand">Drafted {s.draftedPct}%</Badge>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              {data.canManage && ex.aiEnabled && <DraftAllButton rfpId={rfp.id} pending={pendingCount} />}
              {data.canManage && (
                <Button size="sm" variant="secondary" icon={<Plus className="h-4 w-4" />} onClick={() => setAdding(true)}>
                  Add Section
                </Button>
              )}
              {ex.canExtract && ex.aiEnabled && s.sections > 0 && (
                <Button size="sm" variant="secondary" icon={<RefreshCw className="h-4 w-4" />} disabled={extractionBusy(ex)} onClick={() => setReextract(true)}>
                  Re-extract
                </Button>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div role="group" aria-label="Presets" className="inline-flex rounded-md border border-border p-0.5">
              {PRESETS.map((p) => (
                <button
                  key={p.key}
                  type="button"
                  aria-pressed={filters.preset === p.key}
                  onClick={() => setFilters({ ...filters, preset: p.key })}
                  className={`rounded px-3 py-1 text-sm ${filters.preset === p.key ? 'bg-primary text-white' : 'text-ink hover:bg-slate-50'}`}
                >
                  {p.label}
                </button>
              ))}
            </div>
            <Select aria-label="Filter by type" className="h-8 w-44" value={filters.type} onChange={(e) => setFilters({ ...filters, type: e.target.value })}>
              <option value="">All types</option>
              {Object.entries(ROLE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
            {codes && (
              <Select aria-label="Filter by master code" className="h-8 w-52" value={codeFilter} onChange={(e) => setCodeFilter(e.target.value)}>
                <option value="">All master codes</option>
                <option value="__held">Unmapped or untagged</option>
                {codes.filter((c) => !c.code.includes('.')).map((c) => <option key={c.code} value={c.code}>{c.code} {c.subject}</option>)}
              </Select>
            )}
            <Select aria-label="Filter by status" className="h-8 w-44" value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
              <option value="">All statuses</option>
              {['pending', 'drafted', 'submitted', 'changes_requested', 'approved', 'acknowledged', 'confirmed'].map((k) => (
                <option key={k} value={k}>{STATUS_LABEL[k]}</option>
              ))}
            </Select>
            <div className="relative">
              <Search className="pointer-events-none absolute top-2 left-2 h-4 w-4 text-slate-400" aria-hidden />
              <Input aria-label="Search sections" placeholder="Search sections" className="h-8 w-56 pl-8" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
            </div>
            {fetching && <Spinner size="sm" className="text-brand" />}
            <div className="ml-auto flex gap-1">
              <Button size="sm" variant="ghost" onClick={() => setCollapsed(new Set())}>Expand all</Button>
              <Button size="sm" variant="ghost" onClick={() => setCollapsed(new Set(groupIds(data.items)))}>Collapse all</Button>
            </div>
          </div>

          {data.canAssign && leaves.length > 0 && (
            <div role="region" aria-label="Bulk actions" className="flex items-center gap-3 rounded-md border border-cyan-200 bg-cyan-50 px-3 py-2 text-sm">
              <span className="font-medium">{leaves.length} selected</span>
              <Button size="sm" icon={<UserPlus className="h-4 w-4" />} onClick={() => setBulk(true)}>Assign</Button>
              <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>Clear</Button>
            </div>
          )}

          {data.items.length === 0 ? (
            <EmptyState
              icon={<ListChecks className="h-10 w-10" aria-hidden />}
              title={filtering ? 'No sections match the filters' : 'No requirements yet'}
              description={filtering ? 'Change or clear the filters.' : 'Requirements appear here after extraction, or add sections by hand.'}
            />
          ) : (
            <SectionsTable rows={rows} collapsed={collapsed} toggle={toggle} selected={selected} select={select} open={open} canSelect={data.canAssign} codes={codes} canCode={canCode} rfpId={rfp.id} />
          )}
        </CardBody>
      </Card>
      {adding && <AddSectionModal rfpId={rfp.id} items={data.items} onClose={() => setAdding(false)} />}
      {bulk && <BulkAssignModal rfp={rfp} sectionIds={leaves} onClose={() => setBulk(false)} onDone={() => setSelected(new Set())} />}
      {reextract && <ReextractModal rfpId={rfp.id} onClose={() => setReextract(false)} />}
      {findingsOpen && <FindingsModal rfpId={rfp.id} canManage={data.canManage} onClose={() => setFindingsOpen(false)} />}
    </div>
  )
}

/** Above this many visible rows the grid renders only the rows in view (fixed row height), so very large tenders
 * stay fast (M05: 2,000 rows with expand/collapse under 1 s). Smaller trees render every row. */
export const VIRTUAL_THRESHOLD = 200
type MasterCode = MasterCatalog['codes'][number]

const ROW_H = 44
const OVERSCAN = 12

function SectionsTable({
  rows,
  collapsed,
  toggle,
  selected,
  select,
  open,
  canSelect,
  codes,
  canCode,
  rfpId,
}: {
  rows: SectionItem[]
  collapsed: Set<string>
  toggle: (id: string) => void
  selected: Set<string>
  select: (id: string, on: boolean) => void
  open: (i: SectionItem) => void
  canSelect: boolean
  codes: MasterCode[] | null
  canCode: boolean
  rfpId: string
}) {
  const setCode = useSetMasterCode(rfpId)
  const toast = useToast()
  const onCode = useCallback(
    (sectionId: string, code: string) => setCode.mutate({ sectionId, code }, { onError: (e) => toast.error(errorMessage(e)) }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [rfpId],
  )
  const virtual = rows.length > VIRTUAL_THRESHOLD
  const scroller = useRef<HTMLDivElement>(null)
  const [scrollTop, setScrollTop] = useState(0)
  const [viewport, setViewport] = useState(700)
  useEffect(() => {
    if (!virtual || !scroller.current) return
    const el = scroller.current
    const measure = () => setViewport(el.clientHeight || 700)
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [virtual])

  const start = virtual ? Math.max(0, Math.floor(scrollTop / ROW_H) - OVERSCAN) : 0
  const end = virtual ? Math.min(rows.length, Math.ceil((scrollTop + viewport) / ROW_H) + OVERSCAN) : rows.length
  const shown = virtual ? rows.slice(start, end) : rows

  return (
    <div
      ref={scroller}
      onScroll={virtual ? (e) => setScrollTop(e.currentTarget.scrollTop) : undefined}
      className={`overflow-x-auto rounded-md border border-border ${virtual ? 'max-h-[70vh] overflow-y-auto' : ''}`}
    >
      <table className="w-full min-w-[960px] text-sm" aria-label="RFP sections" aria-rowcount={rows.length + 1} data-virtual={virtual || undefined}>
        <thead className="sticky top-0 z-10 bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-600 uppercase">
          <tr>
            <th className="w-8 px-2 py-2"><span className="sr-only">Select</span></th>
            <th className="px-2 py-2">Section</th>
            {codes && <th className="px-2 py-2">Master code</th>}
            <th className="px-2 py-2">Type</th>
            <th className="px-2 py-2">Level</th>
            <th className="px-2 py-2">Status</th>
            <th className="px-2 py-2">Confidence</th>
            <th className="px-2 py-2">Assignee</th>
            <th className="px-2 py-2">Target date</th>
            <th className="px-2 py-2">Updated</th>
          </tr>
        </thead>
        <tbody>
          {virtual && start > 0 && <tr aria-hidden style={{ height: start * ROW_H }} />}
          {shown.map((r, i) => (
            <SectionRow
              key={r.id}
              r={r}
              index={start + i + 2}
              compact={virtual}
              isCollapsed={collapsed.has(r.id)}
              isSelected={selected.has(r.id)}
              canSelect={canSelect}
              toggle={toggle}
              select={select}
              open={open}
              codes={codes}
              onCode={canCode ? onCode : null}
            />
          ))}
          {virtual && end < rows.length && <tr aria-hidden style={{ height: (rows.length - end) * ROW_H }} />}
        </tbody>
      </table>
    </div>
  )
}

const SectionRow = memo(function SectionRow({
  r,
  index,
  compact,
  isCollapsed,
  isSelected,
  canSelect,
  toggle,
  select,
  open,
  codes,
  onCode,
}: {
  r: SectionItem
  index: number
  compact: boolean
  isCollapsed: boolean
  isSelected: boolean
  canSelect: boolean
  toggle: (id: string) => void
  select: (id: string, on: boolean) => void
  open: (i: SectionItem) => void
  codes: MasterCode[] | null
  onCode: ((sectionId: string, code: string) => void) | null
}) {
  const group = r.nodeKind === 'group'
  // Compact rows (large trees) have a fixed height: one line per cell.
  const cell = compact ? 'px-2 py-1 whitespace-nowrap' : 'px-2 py-2'
  return (
    <tr
      data-testid="section-row"
      aria-rowindex={index}
      onClick={() => open(r)}
      style={compact ? { height: ROW_H } : undefined}
      className={`cursor-pointer border-t border-border hover:bg-slate-50 ${r.matched ? '' : 'text-muted'}`}
    >
      <td className={cell} onClick={(e) => e.stopPropagation()}>
        {canSelect && !group && (
          <input type="checkbox" aria-label={`Select ${r.path} ${r.name}`} checked={isSelected} onChange={(e) => select(r.id, e.target.checked)} />
        )}
      </td>
      <td className={compact ? 'max-w-[480px] px-2 py-1' : 'px-2 py-2'}>
        <div className="flex items-start gap-1.5" style={{ paddingLeft: `${r.depth * 1.1}rem` }}>
          {group ? (
            <button
              type="button"
              aria-label={`${isCollapsed ? 'Expand' : 'Collapse'} ${r.name}`}
              aria-expanded={!isCollapsed}
              onClick={(e) => { e.stopPropagation(); toggle(r.id) }}
              className="mt-0.5 rounded p-0.5 text-slate-500 hover:bg-slate-200"
            >
              {isCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
            </button>
          ) : (
            <span className="w-5 shrink-0" />
          )}
          <span className="mt-0.5 shrink-0 rounded bg-slate-100 px-1.5 font-mono text-[11px] text-slate-700">{r.path}</span>
          {compact ? (
            <div className="min-w-0 truncate" title={r.name}>
              <span className={`${group ? 'font-semibold' : 'font-medium'} text-ink`}>{r.name}</span>
              {group && <span className="ml-2 text-xs text-muted">{r.requirementCount} requirements</span>}
              {r.changedByExtraction && <span className="ml-2 text-xs text-amber-700">changed</span>}
              {r.source === 'manual' && <span className="ml-1 text-[11px] text-muted">(added manually)</span>}
            </div>
          ) : (
            <div className="min-w-0">
              <div className={`${group ? 'font-semibold' : 'font-medium'} text-ink`}>{r.name}</div>
              {group && <div className="text-xs text-muted">{r.requirementCount} requirements</div>}
              {r.changedByExtraction && <Badge tone="warning" className="mt-1">Changed in re-extraction</Badge>}
              {r.source === 'manual' && <span className="ml-1 text-[11px] text-muted">(added manually)</span>}
            </div>
          )}
        </div>
      </td>
      {codes && (
        <td className={cell} onClick={(e) => e.stopPropagation()}>
          {group ? '—' : onCode ? (
            <select aria-label={`Master code of ${r.path}`} className="h-7 rounded border border-border bg-white px-1 text-xs" value={r.masterCode ?? ''} title={r.masterCodeSource === 'ai' && !r.masterCodeReviewed ? 'Suggested by AI' : undefined}
              onChange={(e) => e.target.value && onCode(r.id, e.target.value)}>
              <option value="">—</option>
              {codes.filter((c) => !c.code.startsWith('R')).map((c) => <option key={c.code} value={c.code}>{c.code} {c.subject.slice(0, 40)}</option>)}
            </select>
          ) : (
            <Badge tone={r.masterCode === 'U1' || r.masterCode === 'U2' ? 'warning' : 'neutral'}>{r.masterCode ?? '—'}</Badge>
          )}
          {r.masterCodeSource === 'ai' && !r.masterCodeReviewed && <span className="ml-1 text-[10px] text-muted">AI</span>}
        </td>
      )}
      <td className={cell}>{group ? '—' : ROLE_LABEL[r.nodeRole] ?? r.nodeRole}</td>
      <td className={cell}>{!group && r.requiredLevel ? <Badge tone={r.requiredLevel === 'mandatory' ? 'danger' : 'neutral'}>{LEVEL_LABEL[r.requiredLevel]}</Badge> : '—'}</td>
      <td className={cell}>
        {r.status ? (
          <span className={`inline-flex gap-1 ${compact ? '' : 'flex-wrap'}`}>
            <Badge tone={STATUS_TONE[r.status] ?? 'neutral'}>{STATUS_LABEL[r.status] ?? r.status}</Badge>
            {r.needsReapproval && <Badge tone="warning">Needs re-approval</Badge>}
          </span>
        ) : '—'}
      </td>
      <td className={cell}>{!group && r.confidence != null ? `${r.confidence}%` : '—'}</td>
      <td className={cell}>
        <span className="flex -space-x-1">
          {sortedAssignees(r).slice(0, 3).map((a) => (
            <span key={`${a.user.id}-${a.role}`} title={`${a.user.displayName} (${a.role})`}>
              <Avatar text={initials(a.user.displayName)} className="h-7 w-7 text-[10px]" />
            </span>
          ))}
          {!r.assignees.length && <span className="text-muted">—</span>}
        </span>
      </td>
      <td className={cell}>{group ? '—' : r.targetDate ? formatDate(r.targetDate) : <span className="text-muted">(Set)</span>}</td>
      <td className={`${cell} text-xs whitespace-nowrap text-muted`}>{formatDateTime(r.updatedAt)}</td>
    </tr>
  )
})

function ExtractionBanner({ rfp, data }: { rfp: RfpDetail; data: SectionList }) {
  const toast = useToast()
  const extract = useExtract(rfp.id)
  const ex = data.extraction
  const run = () => extract.mutate([], { onSuccess: () => toast.success('Extraction started.'), onError: onErr(toast) })
  if (extractionBusy(ex)) {
    return (
      <div role="status" className="flex items-center gap-3 rounded-md border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-900">
        <Spinner size="sm" />
        <div>
          <div className="font-medium">Extracting requirements from the tender documents…</div>
          <div className="text-xs opacity-80">This page updates automatically. Existing answers are kept.</div>
        </div>
      </div>
    )
  }
  if (ex.status === 'failed') {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-3 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900">
        <AlertTriangle className="h-4 w-4" aria-hidden />
        <span className="flex-1">Requirement extraction failed: {ex.error}</span>
        {ex.canExtract && ex.aiEnabled && <Button size="sm" variant="secondary" loading={extract.isPending} onClick={run}>Try again</Button>}
      </div>
    )
  }
  if (!ex.aiEnabled && data.stats.sections === 0) {
    return (
      <div className="flex items-center gap-3 rounded-md border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
        <Bot className="h-4 w-4" aria-hidden /> AI is not enabled for this deployment. Add sections by hand with “Add Section”.
      </div>
    )
  }
  if (ex.status === 'none' && data.stats.sections === 0 && ex.canExtract) {
    return (
      <div className="flex flex-wrap items-center gap-3 rounded-md border border-cyan-200 bg-cyan-50 px-4 py-3 text-sm text-cyan-900">
        <Sparkles className="h-4 w-4" aria-hidden />
        <span className="flex-1">Requirements have not been extracted yet. Extraction reads the main document and the files ticked “Extract requirements”.</span>
        <Button size="sm" loading={extract.isPending} onClick={run}>Extract requirements</Button>
      </div>
    )
  }
  if (ex.status === 'ready' && ex.model) {
    const st = ex.stats as Record<string, number | boolean>
    return (
      <p className="text-xs text-muted">
        Last extraction {formatDateTime(ex.finishedAt)} · {String(st.files ?? 0)} file(s), {String(st.chunks ?? 0)} part(s) · model {ex.model}
        {Number(st.droppedNodes ?? 0) > 0 && ` · ${String(st.droppedNodes)} item(s) without a valid page reference were not imported`}
        {st.truncated ? ' · the tender was too long to extract in full' : ''}
      </p>
    )
  }
  return null
}

function CompletenessBanner({ count, onShow }: { count: number; onShow: () => void }) {
  return (
    <div role="status" className="flex flex-wrap items-center gap-3 rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
      <AlertTriangle className="h-4 w-4" aria-hidden />
      <span className="flex-1">{count} sentence(s) with shall / must / required may be missing from the requirements.</span>
      <Button size="sm" variant="secondary" onClick={onShow}>Show them</Button>
    </div>
  )
}

function FindingsModal({ rfpId, canManage, onClose }: { rfpId: string; canManage: boolean; onClose: () => void }) {
  const toast = useToast()
  const findings = useFindings(rfpId, true)
  const act = useFindingAction(rfpId)
  return (
    <Modal open size="lg" onOpenChange={(o) => !o && onClose()} title="Possibly missed requirements" description="Sentences in the tender that state an obligation but are not covered by any requirement. Add them as a section or dismiss them." footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      {findings.isPending ? (
        <div className="py-6 text-center"><Spinner className="text-brand" /></div>
      ) : findings.isError ? (
        <ErrorState error={findings.error} />
      ) : findings.data.length === 0 ? (
        <p className="text-sm text-muted">Nothing left to review.</p>
      ) : (
        <ul className="space-y-3">
          {findings.data.map((f) => (
            <li key={f.id} className="rounded-md border border-border p-3">
              <p className="text-sm text-ink">{f.text}</p>
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs text-muted">{f.filename} · page {f.pageNo}</span>
                {canManage && (
                  <span className="flex gap-2">
                    <Button size="sm" loading={act.isPending} onClick={() => act.mutate({ id: f.id, action: 'add' }, { onSuccess: () => toast.success('Added as a requirement.'), onError: onErr(toast) })}>Add as requirement</Button>
                    <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: f.id, action: 'dismiss' }, { onError: onErr(toast) })}>Dismiss</Button>
                  </span>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  )
}

function SnapshotBanner({ rfp, snapshot }: { rfp: RfpDetail; snapshot: NonNullable<SectionList['extraction']['snapshot']> }) {
  const toast = useToast()
  const act = useSnapshotAction(rfp.id)
  const [open, setOpen] = useState(false)
  return (
    <>
      <div role="status" className="flex flex-wrap items-center gap-3 rounded-md border border-violet-200 bg-violet-50 px-4 py-3 text-sm text-violet-900">
        <RefreshCw className="h-4 w-4" aria-hidden />
        <span className="flex-1">
          Re-extraction on {formatDateTime(snapshot.createdAt)}: {snapshot.added.length} added, {snapshot.changed.length} changed, {snapshot.removed.length} removed.
        </span>
        <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>Review changes</Button>
        <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: snapshot.id, action: 'dismiss' }, { onError: onErr(toast) })}>Dismiss</Button>
      </div>
      {open && (
        <Modal
          open
          size="lg"
          onOpenChange={(o) => !o && setOpen(false)}
          title="Changes from re-extraction"
          description="Answers of unchanged and changed clauses were kept. Removed sections keep their answers and can be restored."
          footer={
            <>
              <Button variant="secondary" onClick={() => setOpen(false)}>Close</Button>
              {snapshot.removed.length > 0 && (
                <Button loading={act.isPending} onClick={() => act.mutate({ id: snapshot.id, action: 'restore' }, { onSuccess: () => { toast.success('Removed sections restored.'); setOpen(false) }, onError: onErr(toast) })}>
                  Restore removed sections
                </Button>
              )}
            </>
          }
        >
          {(['added', 'changed', 'removed'] as const).map((k) => (
            <div key={k} className="mb-4">
              <h3 className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">{k} ({snapshot[k].length})</h3>
              {snapshot[k].length === 0 ? <p className="text-sm text-muted">None</p> : (
                <ul className="list-disc pl-5 text-sm">
                  {snapshot[k].map((x, i) => (
                    <li key={`${k}-${i}`}>
                      <span className="font-mono text-xs">{String(x.path)}</span> {String(x.name)}
                      {k === 'removed' && Number(x.responses) > 0 ? <span className="text-xs text-muted"> · {String(x.responses)} answer version(s) kept</span> : null}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </Modal>
      )}
    </>
  )
}

function ReextractModal({ rfpId, onClose }: { rfpId: string; onClose: () => void }) {
  const toast = useToast()
  const extract = useExtract(rfpId)
  return (
    <Modal
      open
      onOpenChange={(o) => !o && onClose()}
      title="Re-extract requirements?"
      description="The tender is read again. Unchanged clauses keep their answers and assignments, changed clauses are updated and flagged, removed clauses can be restored. Manual sections are never removed."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={extract.isPending} onClick={() => extract.mutate([], { onSuccess: () => { toast.success('Re-extraction started.'); onClose() }, onError: onErr(toast) })}>
            Re-extract
          </Button>
        </>
      }
    >
      <p className="text-sm text-muted">Files ticked “Extract requirements” on the Assets tab are used. Superseded files are skipped.</p>
    </Modal>
  )
}

function AddSectionModal({ rfpId, items, onClose }: { rfpId: string; items: SectionItem[]; onClose: () => void }) {
  const toast = useToast()
  const create = useCreateSection(rfpId)
  const [parentId, setParentId] = useState('')
  const [name, setName] = useState('')
  const [text, setText] = useState('')
  const [role, setRole] = useState('requirement')
  const [level, setLevel] = useState('mandatory')
  const [type, setType] = useState('other')
  return (
    <Modal
      open
      onOpenChange={(o) => !o && onClose()}
      title="Add section"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            disabled={!name.trim()}
            loading={create.isPending}
            onClick={() =>
              create.mutate(
                {
                  parentId: parentId || null,
                  name,
                  requirementText: text,
                  nodeRole: role as 'requirement',
                  requiredLevel: level as 'mandatory',
                  responseFormat: 'prose',
                  sectionType: type as 'other',
                },
                { onSuccess: () => { toast.success('Section added.'); onClose() }, onError: onErr(toast) },
              )
            }
          >
            Add
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="Parent section">
          {(id) => (
            <Select id={id} value={parentId} onChange={(e) => setParentId(e.target.value)}>
              <option value="">(Top level)</option>
              {items.map((i) => <option key={i.id} value={i.id}>{`${i.path} ${i.name}`}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Name" required>{(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Requirement text">
          {(id) => <textarea id={id} rows={4} value={text} onChange={(e) => setText(e.target.value)} className="block w-full rounded-md border border-border px-3 py-2 text-sm" />}
        </Field>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Type">
            {(id) => (
              <Select id={id} value={role} onChange={(e) => setRole(e.target.value)}>
                {Object.entries(ROLE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </Select>
            )}
          </Field>
          <Field label="Required level">
            {(id) => (
              <Select id={id} value={level} onChange={(e) => setLevel(e.target.value)}>
                <option value="mandatory">Mandatory</option>
                <option value="good_to_have">Good to have</option>
                <option value="none">None</option>
              </Select>
            )}
          </Field>
          <Field label="Category">
            {(id) => (
              <Select id={id} value={type} onChange={(e) => setType(e.target.value)}>
                {SECTION_TYPES.map((t) => <option key={t} value={t}>{typeLabel(t)}</option>)}
              </Select>
            )}
          </Field>
        </div>
      </div>
    </Modal>
  )
}

function BulkAssignModal({ rfp, sectionIds, onClose, onDone }: { rfp: RfpDetail; sectionIds: string[]; onClose: () => void; onDone: () => void }) {
  const toast = useToast()
  const users = useAssignableUsers(rfp.domains.map((d) => d.code))
  const bulk = useBulkAssign(rfp.id)
  const [userId, setUserId] = useState('')
  const [role, setRole] = useState<AssigneeRole>('contributor')
  const [target, setTarget] = useState('')
  return (
    <Modal
      open
      onOpenChange={(o) => !o && onClose()}
      title={`Assign ${sectionIds.length} section(s)`}
      description="Contributors and reviewers need an owner on every selected section. If any section cannot be assigned, nothing is changed."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            disabled={!userId}
            loading={bulk.isPending}
            onClick={() =>
              bulk.mutate(
                { sectionIds, userId, role, targetDate: target || null },
                {
                  onSuccess: (r) => { toast.success(`${r.updated} section(s) assigned.`); onDone(); onClose() },
                  onError: (e) => {
                    const errs = e instanceof ApiError ? (e.problem as unknown as { errors?: { reason: string }[] }).errors : undefined
                    toast.error(errs?.length ? `${errs.length} section(s) cannot be assigned (${errs[0]?.reason.replace('_', ' ')}). Nothing was changed.` : e instanceof ApiError ? e.message : 'Failed.')
                  },
                },
              )
            }
          >
            Assign
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="User" required>
          {(id) => (
            <Select id={id} value={userId} onChange={(e) => setUserId(e.target.value)}>
              <option value="">Choose a user…</option>
              {(users.data ?? []).map((u) => <option key={u.id} value={u.id}>{`${u.displayName} (${u.email})`}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Role">
          {(id) => (
            <Select id={id} value={role} onChange={(e) => setRole(e.target.value as AssigneeRole)}>
              <option value="owner">Owner</option>
              <option value="contributor">Contributor</option>
              <option value="reviewer">Reviewer</option>
            </Select>
          )}
        </Field>
        <Field label="Target date (optional)">{(id) => <Input id={id} type="date" value={target} onChange={(e) => setTarget(e.target.value)} />}</Field>
      </div>
    </Modal>
  )
}



function DraftAllButton({ rfpId, pending }: { rfpId: string; pending: number }) {
  const toast = useToast()
  const run = useBulkDraft(rfpId)
  const act = useBulkDraftAction(rfpId)
  const active = run.data?.status === 'running' || run.data?.status === 'paused'
  return (
    <Button size="sm" icon={<Sparkles className="h-4 w-4" />} disabled={!pending || active} loading={act.isPending}
      onClick={() => act.mutate({ kind: 'start' }, { onSuccess: () => toast.success('Drafting all pending sections…'), onError: onErr(toast) })}>
      Draft all pending ({pending})
    </Button>
  )
}

/** Progress of "Draft all pending", with Pause / Resume / Cancel (AI_WORKFLOW §6 bulk draft). A run whose worker
 * was lost (restart during a deploy) is shown as stalled, with Resume and Cancel instead of a spinner. */
function BulkDraftBar({ rfpId, canManage }: { rfpId: string; canManage: boolean }) {
  const toast = useToast()
  const run = useBulkDraft(rfpId)
  const act = useBulkDraftAction(rfpId)
  const r = run.data
  if (!r || (r.status !== 'running' && r.status !== 'paused')) return null
  const pct = r.total ? Math.round((100 * (r.done + r.failed)) / r.total) : 0
  const live = r.status === 'running' && !r.stalled
  const label = live ? 'Drafting with AI' : r.stalled ? 'Drafting stopped (no progress for 15 minutes)' : 'Drafting paused'
  const run1 = (kind: 'pause' | 'resume' | 'cancel', done?: string) =>
    act.mutate({ kind, runId: r.id }, { onSuccess: () => done && toast.success(done), onError: onErr(toast) })
  return (
    <div role="status" className="flex flex-wrap items-center gap-3 rounded-md border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-900">
      {live ? <Spinner size="sm" /> : <Sparkles className="h-4 w-4" aria-hidden />}
      <span className="flex-1">
        {label}: {r.done + r.failed} of {r.total} sections ({pct}%)
        {r.failed ? ` · ${r.failed} failed` : ''}
        {r.lastError && <span className="mt-1 block text-xs text-red-700">Last failure: {r.lastError}</span>}
        {!live && <span className="mt-1 block text-xs text-sky-800">Resume carries on with this run; Cancel ends it so you can start a fresh “Draft all pending”.</span>}
      </span>
      <div className="h-2 w-40 overflow-hidden rounded bg-sky-100" aria-hidden><div className="h-2 bg-sky-600" style={{ width: `${pct}%` }} /></div>
      {canManage && (live
        ? <Button size="sm" variant="secondary" onClick={() => run1('pause')}>Pause drafting</Button>
        : <Button size="sm" variant="secondary" loading={act.isPending} onClick={() => run1('resume')}>Resume</Button>)}
      {canManage && !live && (
        <Button size="sm" variant="ghost" loading={act.isPending} onClick={() => run1('cancel', 'Drafting run cancelled.')}>Cancel run</Button>
      )}
    </div>
  )
}
