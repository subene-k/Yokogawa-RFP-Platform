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
  includeArchived: boolean
  page: number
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
          proposalType: f.proposalType || undefined, includeArchived: f.includeArchived || undefined, page: f.page, pageSize: 50,
        },
      }),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (busy(q.state.data?.items) ? 2500 : false),
  })
}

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

export function useLibraryUpload() {
  const done = useInvalidate()
  return useMutation({
    mutationFn: ({ files, meta }: { files: File[]; meta: UploadMeta }) => {
      const form = new FormData()
      form.append('data', JSON.stringify(meta))
      for (const f of files) form.append('files', f, f.name)
      return apiUpload<LibraryUploadResult>('/library/items', form)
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
      return run
    },
    refetchInterval: (q) => (q.state.data?.status === 'running' ? 2500 : false),
  })
}

export function useBulkDraftAction(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (a: { kind: 'start' } | { kind: 'pause' | 'resume'; runId: string }) =>
      a.kind === 'start'
        ? apiFetch<DraftRun>(`/rfps/${rfpId}/bulk-draft`, { method: 'POST', body: {} })
        : apiFetch<DraftRun>(`/rfps/${rfpId}/bulk-draft/${a.runId}/${a.kind}`, { method: 'POST' }),
    onSuccess: (run) => {
      qc.setQueryData(['rfps', 'bulk-draft', rfpId], run)
      void qc.invalidateQueries({ queryKey: ['requirements', rfpId] })
    },
  })
}

export const APPROVAL_LABEL: Record<string, string> = { draft: 'Draft', approved: 'Approved', outdated: 'Outdated' }
export const INDEX_LABEL: Record<string, string> = { pending: 'Queued', processing: 'Indexing…', indexed: 'Indexed', failed: 'Failed' }
