import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, apiFetch, apiUpload } from '@/api/client'
import { reqKeys } from '@/pages/rfps/requirements.api'
import type {
  ArchitectureCandidate,
  ExportVersion,
  MasterCatalog,
  OutlineClause,
  OutlineExportRequest,
  OutlinePatch,
  ProposalOutline,
} from '@/api/types'

export const outlineKeys = {
  outline: (rfpId: string) => ['outline', rfpId] as const,
  catalog: (id: string) => ['master-catalog', id] as const,
  candidates: (rfpId: string) => ['outline', rfpId, 'architecture-candidates'] as const,
}

/** The RFP's proposal outline. `null` when the RFP has no proposal type with a master TOC (409 no_master_catalog). */
export function useOutline(rfpId: string) {
  return useQuery({
    queryKey: outlineKeys.outline(rfpId),
    queryFn: async () => {
      try {
        return await apiFetch<ProposalOutline>(`/rfps/${rfpId}/outline`)
      } catch (e) {
        if (e instanceof ApiError && e.code === 'no_master_catalog') return null
        throw e
      }
    },
  })
}

export function useMasterCatalog(id: string | null | undefined) {
  return useQuery({
    queryKey: outlineKeys.catalog(id ?? ''),
    queryFn: () => apiFetch<MasterCatalog>(`/master-catalogs/${id}`),
    enabled: !!id,
    staleTime: 60 * 60 * 1000,
  })
}

function useRefresh(rfpId: string) {
  const qc = useQueryClient()
  return (data?: ProposalOutline | null) => {
    if (data) qc.setQueryData(outlineKeys.outline(rfpId), data)
    void qc.invalidateQueries({ queryKey: outlineKeys.outline(rfpId) })
  }
}

export function usePatchOutline(rfpId: string) {
  const refresh = useRefresh(rfpId)
  return useMutation({
    mutationFn: (body: OutlinePatch) => apiFetch<ProposalOutline>(`/rfps/${rfpId}/outline`, { method: 'PATCH', body }),
    onSuccess: (d) => refresh(d),
    onError: () => refresh(),
  })
}

export function useStartTagging(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (onlyUntagged: boolean) =>
      apiFetch<{ jobId: string; status: string }>(`/rfps/${rfpId}/outline/tagging?onlyUntagged=${onlyUntagged}`, { method: 'POST' }),
    onSettled: () => {
      // Tagging runs as a background job (batches of 40 clauses): refresh while it is likely still running.
      for (const ms of [0, 3_000, 8_000, 15_000, 30_000, 60_000]) {
        setTimeout(() => {
          void qc.invalidateQueries({ queryKey: outlineKeys.outline(rfpId) })
          void qc.invalidateQueries({ queryKey: reqKeys.all(rfpId) })
        }, ms)
      }
    },
  })
}

export function useApplyOwners(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<{ assigned: number; skipped: number }>(`/rfps/${rfpId}/outline/apply-owners`, { method: 'POST' }),
    onSettled: () => void qc.invalidateQueries({ queryKey: reqKeys.all(rfpId) }),
  })
}

export function useSetMasterCode(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (a: { sectionId: string; code: string }) =>
      apiFetch<OutlineClause>(`/sections/${a.sectionId}/master-code`, { method: 'PUT', body: { code: a.code } }),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: outlineKeys.outline(rfpId) })
      void qc.invalidateQueries({ queryKey: reqKeys.all(rfpId) })
    },
  })
}

export function useArchitectureCandidates(rfpId: string, enabled: boolean) {
  return useQuery({
    queryKey: outlineKeys.candidates(rfpId),
    queryFn: () => apiFetch<ArchitectureCandidate[]>(`/rfps/${rfpId}/outline/architecture/candidates`),
    enabled,
  })
}

export function useArchitectureAction(rfpId: string) {
  const refresh = useRefresh(rfpId)
  return useMutation({
    mutationFn: (a: { assetId?: string; reviewed?: boolean; file?: File }) => {
      if (a.file) {
        const form = new FormData()
        form.append('file', a.file)
        return apiUpload<ProposalOutline>(`/rfps/${rfpId}/outline/architecture/upload`, form)
      }
      return apiFetch<ProposalOutline>(`/rfps/${rfpId}/outline/architecture`, {
        method: 'PUT',
        body: { assetId: a.assetId ?? null, reviewed: a.reviewed ?? null },
      })
    },
    onSuccess: (d) => refresh(d),
  })
}

export function useOutlineExport(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: OutlineExportRequest) =>
      apiFetch<ExportVersion>(`/rfps/${rfpId}/outline/exports`, { method: 'POST', body }),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['exports', rfpId] }),
  })
}
