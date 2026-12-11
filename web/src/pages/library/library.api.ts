import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch, apiUpload } from '@/api/client'
import type {
  DraftRun,
  Guideline,
  LibraryItem,
  LibraryItemDetail,
  LibraryMatch,
  LibraryPage,
  LibrarySearchHit,
  LibraryUploadResult,
  Page,
  TagDimension,
} from '@/api/types'

export interface LibraryFilters {
  q: string
  domain: string
  approval: string
  tag: string
  proposalType: string
  folder: string
  includeArchived: boolean
  page: number
}

export interface LibraryFolder {
  path: string
  count: number
}

export const libKeys = {
  all: ['library'] as const,
  list: (f: LibraryFilters) => ['library', 'list', f] as const,
  item: (id: string) => ['library', 'item', id] as const,
  taxonomy: (all: boolean) => ['library', 'taxonomy', all] as const,
  guideline: (domain: string) => ['library', 'guideline', domain] as const,
}

const busy = (items: { indexStatus: string }[] | undefined) => !!items?.some((i) => i.indexStatus === 'pending' || i.indexStatus === 'processing')

export function useLibraryItems(f: LibraryFilters) {
  return useQuery({
    queryKey: libKeys.list(f),
    queryFn: ({ signal }) =>
      apiFetch<Page<LibraryItem>>('/library/items', {
        signal,
        query: {
          q: f.q || undefined, domain: f.domain || undefined, approval: f.approval || undefined, tag: f.tag || undefined,
          proposalType: f.proposalType || undefined, folder: f.folder || undefined, includeArchived: f.includeArchived || undefined, page: f.page, pageSize: 50,
        },
      }),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (busy(q.state.data?.items) ? 2500 : false),
  })
}

export const useLibraryFolders = () =>
  useQuery({
    queryKey: ['library', 'folders'],
    queryFn: ({ signal }) => apiFetch<LibraryFolder[]>('/library/folders', { signal }),
    staleTime: 30_000,
  })

export const useLibraryItem = (id: string | null) =>
  useQuery({
    queryKey: libKeys.item(id ?? ''),
    queryFn: ({ signal }) => apiFetch<LibraryItemDetail>(`/library/items/${id}`, { signal }),
    enabled: !!id,
    refetchInterval: (q) => (busy(q.state.data ? [q.state.data] : undefined) ? 2500 : false),
  })

export const useLibraryPage = (id: string | null, page: number) =>
  useQuery({
    queryKey: ['library', 'page', id, page],
    queryFn: ({ signal }) => apiFetch<LibraryPage>(`/library/items/${id}/pages/${page}`, { signal }),
    enabled: !!id && page > 0,
  })

export const useTaxonomy = (includeInactive = false) =>
  useQuery({
    queryKey: libKeys.taxonomy(includeInactive),
    queryFn: ({ signal }) => apiFetch<TagDimension[]>('/library/taxonomy', { signal, query: { includeInactive: includeInactive || undefined } }),
    staleTime: 60_000,
  })

function useInvalidate() {
  const qc = useQueryClient()
  return () => void qc.invalidateQueries({ queryKey: libKeys.all })
}

export interface UploadMeta {
  domain: string
  proposalTypes: string[]
  folder?: string | null
  notes?: string | null
  approve: boolean
  relativePaths?: string[]
}

// Large folders (training packs of several hundred MB) are sent in small batches: each request stays well inside
// the proxy's body-size and time limits, and one failed batch does not lose the others.
export const UPLOAD_BATCH_FILES = 20
export const UPLOAD_BATCH_BYTES = 40 * 1024 * 1024
const JUNK_FILE = /^(thumbs\.db|desktop\.ini|\.ds_store|~\$.*|\._.*)$/i

export interface UploadEntry {
  file: File
  relativePath: string
}

export function uploadBatches(entries: UploadEntry[]): UploadEntry[][] {
  const out: UploadEntry[][] = []
  let cur: UploadEntry[] = []
  let size = 0
  for (const e of entries) {
    if (cur.length && (cur.length >= UPLOAD_BATCH_FILES || size + e.file.size > UPLOAD_BATCH_BYTES)) {
      out.push(cur)
      cur = []
      size = 0
    }
    cur.push(e)
    size += e.file.size
  }
  if (cur.length) out.push(cur)
  return out
}

export function useLibraryUpload() {
  const done = useInvalidate()
  return useMutation({
    mutationFn: async ({ entries, meta, onProgress }: { entries: UploadEntry[]; meta: Omit<UploadMeta, 'relativePaths'>; onProgress?: (done: number, total: number) => void }) => {
      const result: LibraryUploadResult = { items: [], rejected: [] }
      const wanted = entries.filter((e) => !JUNK_FILE.test(e.file.name))
      const batches = uploadBatches(wanted)
      for (const [i, batch] of batches.entries()) {
        onProgress?.(i, batches.length)
        const form = new FormData()
        const rel = batch.map((e) => e.relativePath)
        form.append('data', JSON.stringify({ ...meta, relativePaths: rel.some(Boolean) ? rel : undefined }))
        for (const e of batch) form.append('files', e.file, e.file.name)
        try {
          const r = await apiUpload<LibraryUploadResult>('/library/items', form)
          result.items.push(...r.items)
          result.rejected.push(...r.rejected)
        } catch (err) {
          const reason = err instanceof Error ? err.message : 'Upload failed'
          result.rejected.push(...batch.map((e) => ({ filename: e.relativePath || e.file.name, reason })))
        }
      }
      onProgress?.(batches.length, batches.length)
      return result
    },
    onSuccess: done,
  })
}

export type LibraryAction =
  | { kind: 'update'; body: Record<string, unknown>; version?: number }
  | { kind: 'archive' | 'restore' | 'reindex' | 'retag' }
  | { kind: 'share'; shared: boolean; reason: string }
  | { kind: 'version'; file: File }

export function useLibraryAction(id: string) {
  const done = useInvalidate()
  return useMutation({
    mutationFn: (a: LibraryAction): Promise<unknown> => {
      const base = `/library/items/${id}`
      switch (a.kind) {
        case 'update':
          return apiFetch(base, { method: 'PATCH', body: a.body, ifMatch: a.version })
        case 'share':
          return apiFetch(`${base}/share`, { method: 'POST', body: { shared: a.shared, reason: a.reason } })
        case 'version': {
          const form = new FormData()
          form.append('file', a.file, a.file.name)
          return apiUpload(`${base}/versions`, form)
        }
        default:
          return apiFetch(`${base}/${a.kind}`, { method: 'POST' })
      }
    },
    onSuccess: done,
  })
}

export function useLibrarySearch() {
  return useMutation({
    mutationFn: (body: { query: string; domain?: string; approvedOnly?: boolean }) =>
      apiFetch<LibrarySearchHit[]>('/library/search', { method: 'POST', body: { k: 15, ...body } }),
  })
}

export function useTaxonomyAction() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (a: { kind: 'add'; key: string; value: string; domain: string | null } | { kind: 'active'; id: string; active: boolean }) =>
      a.kind === 'add'
        ? apiFetch<TagDimension[]>(`/library/taxonomy/${a.key}/values`, { method: 'POST', body: { value: a.value, domain: a.domain } })
        : apiFetch<TagDimension[]>(`/library/taxonomy/values/${a.id}`, { method: 'PATCH', body: { isActive: a.active } }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['library', 'taxonomy'] }),
  })
}

export const useDomainGuideline = (domain: string) =>
  useQuery({ queryKey: libKeys.guideline(domain), queryFn: ({ signal }) => apiFetch<Guideline>(`/library/guidelines/${domain}`, { signal }) })

export function useSaveDomainGuideline(domain: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (text: string) => apiFetch<Guideline>(`/library/guidelines/${domain}`, { method: 'PUT', body: { text } }),
    onSuccess: (g) => qc.setQueryData(libKeys.guideline(domain), g),
  })
}

// ---- RFP settings (response guidelines) and drafting

export const useRfpGuideline = (rfpId: string) =>
  useQuery({ queryKey: ['rfps', 'guideline', rfpId], queryFn: ({ signal }) => apiFetch<Guideline>(`/rfps/${rfpId}/settings`, { signal }) })

export function useSaveRfpGuideline(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (text: string) => apiFetch<Guideline>(`/rfps/${rfpId}/settings`, { method: 'PUT', body: { text } }),
    onSuccess: (g) => qc.setQueryData(['rfps', 'guideline', rfpId], g),
  })
}

export const useLibraryMatches = (sectionId: string, enabled: boolean) =>
  useQuery({
    queryKey: ['section', sectionId, 'matches'],
    queryFn: ({ signal }) => apiFetch<LibraryMatch[]>(`/sections/${sectionId}/library-matches`, { signal, query: { k: 3 } }),
    enabled,
    staleTime: 60_000,
  })

export function useBulkDraft(rfpId: string) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: ['rfps', 'bulk-draft', rfpId],
    queryFn: async ({ signal }) => {
      const run = await apiFetch<DraftRun | null>(`/rfps/${rfpId}/bulk-draft/latest`, { signal })
      // Refresh the grid as sections get drafted, and once more when the run ends.
      void qc.invalidateQueries({ queryKey: ['requirements', rfpId] })
      void qc.invalidateQueries({ queryKey: ['compliance', rfpId] })
      return run
    },
    refetchInterval: (q) => (q.state.data?.status === 'running' ? 2500 : false),
  })
}

export function useBulkDraftAction(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (a: { kind: 'start' } | { kind: 'pause' | 'resume' | 'cancel'; runId: string }) =>
      a.kind === 'start'
        ? apiFetch<DraftRun>(`/rfps/${rfpId}/bulk-draft`, { method: 'POST', body: {} })
        : apiFetch<DraftRun>(`/rfps/${rfpId}/bulk-draft/${a.runId}/${a.kind}`, { method: 'POST' }),
    onSuccess: (run) => {
      qc.setQueryData(['rfps', 'bulk-draft', rfpId], run)
      void qc.invalidateQueries({ queryKey: ['requirements', rfpId] })
      void qc.invalidateQueries({ queryKey: ['compliance', rfpId] })
    },
  })
}

export const APPROVAL_LABEL: Record<string, string> = { draft: 'Draft', approved: 'Approved', outdated: 'Outdated' }
export const INDEX_LABEL: Record<string, string> = { pending: 'Queued', processing: 'Indexing…', indexed: 'Indexed', failed: 'Failed' }
