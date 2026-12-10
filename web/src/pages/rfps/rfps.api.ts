import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch, apiUpload } from '@/api/client'
import type {
  AssignableUser,
  FilesAddResult,
  FileUpdate,
  HomeCounts,
  Page,
  ProposalType,
  ProposalTypeCreate,
  ProposalTypeUpdate,
  RfpCreate,
  RfpCreateResult,
  RfpDetail,
  RfpFile,
  RfpListItem,
  RfpUpdate,
} from '@/api/types'

export interface RfpListParams {
  q: string
  status: string[]
  domain: string
  proposalType?: string
  mine: boolean
  archived: boolean
  sort: string
  page: number
  pageSize: number
}

export const rfpKeys = {
  all: ['rfps'] as const,
  list: (p: RfpListParams) => ['rfps', 'list', p] as const,
  detail: (id: string) => ['rfps', 'detail', id] as const,
  assignable: (domains: string[]) => ['rfps', 'assignable', [...domains].sort()] as const,
  proposalTypes: (all: boolean) => ['proposal-types', all] as const,
  home: ['home'] as const,
}

/** RFP list. The UI filters by one status at a time (Emplay-style); the API also accepts repeated `status`. */
export function useRfpList(p: RfpListParams) {
  return useQuery({
    queryKey: rfpKeys.list(p),
    queryFn: ({ signal }) =>
      apiFetch<Page<RfpListItem>>('/rfps', {
        signal,
        query: {
          q: p.q, status: p.status[0], domain: p.domain, proposalType: p.proposalType, mine: p.mine || undefined,
          archived: p.archived || undefined, sort: p.sort, page: p.page, pageSize: p.pageSize,
        },
      }),
    placeholderData: keepPreviousData,
  })
}

// Files still being read: refresh the RFP until they are done (whatever tab is open).
const filesBusy = (d: RfpDetail | undefined) =>
  !!d?.files?.some((f) => f.parseStatus === 'pending' || f.parseStatus === 'processing')

export const useRfp = (id: string) =>
  useQuery({
    queryKey: rfpKeys.detail(id),
    queryFn: ({ signal }) => apiFetch<RfpDetail>(`/rfps/${id}`, { signal }),
    refetchInterval: (q) => (filesBusy(q.state.data) ? 3000 : false),
  })

/** Users who can own or join an RFP: active members of any of the given business domains. */
export const useAssignableUsers = (domains: string[]) =>
  useQuery({
    queryKey: rfpKeys.assignable(domains),
    queryFn: () => apiFetch<AssignableUser[]>('/rfps/assignable-users', { query: { domain: domains } }),
    enabled: domains.length > 0,
  })

/** Proposal types the caller can choose (their domains). Admins can include inactive ones. */
export const useProposalTypes = (includeInactive = false) =>
  useQuery({
    queryKey: rfpKeys.proposalTypes(includeInactive),
    queryFn: () => apiFetch<ProposalType[]>('/proposal-types', { query: { includeInactive: includeInactive || undefined } }),
    staleTime: 5 * 60_000,
  })

export function useSaveProposalType() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (a: { id: string; patch: ProposalTypeUpdate } | { create: ProposalTypeCreate }) =>
      'create' in a
        ? apiFetch<ProposalType>('/proposal-types', { method: 'POST', body: a.create })
        : apiFetch<ProposalType>(`/proposal-types/${a.id}`, { method: 'PATCH', body: a.patch }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['proposal-types'] }),
  })
}

export const useHomeCounts = () => useQuery({ queryKey: [...rfpKeys.home, 'counts'], queryFn: () => apiFetch<HomeCounts>('/home/counts') })
export const useHomeActivity = () =>
  useQuery({ queryKey: [...rfpKeys.home, 'activity'], queryFn: () => apiFetch<RfpListItem[]>('/home/activity') })

function useInvalidate() {
  const qc = useQueryClient()
  return (id?: string) => {
    void qc.invalidateQueries({ queryKey: rfpKeys.all })
    void qc.invalidateQueries({ queryKey: rfpKeys.home })
    if (id) void qc.invalidateQueries({ queryKey: rfpKeys.detail(id) })
  }
}

export function useCreateRfp() {
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: ({ data, files }: { data: RfpCreate; files: File[] }) => {
      const form = new FormData()
      form.append('data', JSON.stringify(data))
      for (const f of files) form.append('files', f, f.name)
      return apiUpload<RfpCreateResult>('/rfps', form)
    },
    onSuccess: () => invalidate(),
  })
}

export function useUpdateRfp(id: string) {
  const qc = useQueryClient()
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: ({ patch, version }: { patch: RfpUpdate; version: number }) =>
      apiFetch<RfpDetail>(`/rfps/${id}`, { method: 'PATCH', body: patch, ifMatch: version }),
    onSuccess: (data) => {
      qc.setQueryData(rfpKeys.detail(id), data)
      invalidate()
    },
  })
}

export function useRfpAction(id: string) {
  const qc = useQueryClient()
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: (a: { kind: 'archive' | 'restore' } | { kind: 'transition'; to: string } | { kind: 'outcome'; outcome: string; reason?: string; reasonCode?: string | null; competitor?: string | null; pricePosition?: string | null }) => {
      if (a.kind === 'transition') return apiFetch<RfpDetail>(`/rfps/${id}/transition`, { method: 'POST', body: { to: a.to } })
      if (a.kind === 'outcome')
        return apiFetch<RfpDetail>(`/rfps/${id}/outcome`, { method: 'PATCH', body: { outcome: a.outcome, reason: a.reason || null, reasonCode: a.reasonCode || null, competitor: a.competitor || null, pricePosition: a.pricePosition || null } })
      return apiFetch<RfpDetail>(`/rfps/${id}/${a.kind}`, { method: 'POST' })
    },
    onSuccess: (data) => {
      qc.setQueryData(rfpKeys.detail(id), data)
      invalidate()
    },
  })
}

export function useTeam(id: string) {
  const qc = useQueryClient()
  const set = (data: RfpDetail) => qc.setQueryData(rfpKeys.detail(id), data)
  return {
    add: useMutation({
      mutationFn: (b: { userId: string; role: 'contributor' | 'reviewer' }) =>
        apiFetch<RfpDetail>(`/rfps/${id}/members`, { method: 'PUT', body: b }),
      onSuccess: set,
    }),
    remove: useMutation({
      mutationFn: (userId: string) => apiFetch<RfpDetail>(`/rfps/${id}/members/${userId}`, { method: 'DELETE' }),
      onSuccess: set,
    }),
  }
}

export function useFiles(id: string) {
  const invalidate = useInvalidate()
  return {
    upload: useMutation({
      mutationFn: ({ files, role, include }: { files: File[]; role: string; include: boolean }) => {
        const form = new FormData()
        for (const f of files) form.append('files', f, f.name)
        form.append('role', role)
        form.append('includeInExtraction', String(include))
        return apiUpload<FilesAddResult>(`/rfps/${id}/files`, form)
      },
      onSuccess: () => invalidate(id),
    }),
    update: useMutation({
      mutationFn: ({ fileId, patch }: { fileId: string; patch: FileUpdate }) =>
        apiFetch<RfpFile>(`/rfps/${id}/files/${fileId}`, { method: 'PATCH', body: patch }),
      onSuccess: () => invalidate(id),
    }),
    remove: useMutation({
      mutationFn: (fileId: string) => apiFetch<void>(`/rfps/${id}/files/${fileId}`, { method: 'DELETE' }),
      onSuccess: () => invalidate(id),
    }),
  }
}

export function downloadUrl(rfpId: string, fileId: string): string {
  return `/api/v1/rfps/${rfpId}/files/${fileId}/download`
}
