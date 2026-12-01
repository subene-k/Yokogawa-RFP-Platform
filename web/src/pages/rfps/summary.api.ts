import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/api/client'
import type { PageOut, ProcessingOut, SummaryOut } from '@/api/types'
import { rfpKeys } from './rfps.api'

export const summaryKey = (rfpId: string) => ['rfps', 'summary', rfpId] as const

/** True while documents are being processed or a summary is being generated. */
export function isBusy(s: SummaryOut | undefined): boolean {
  if (!s) return false
  const job = s.processing.latestJob
  return (
    s.status === 'pending' ||
    s.status === 'running' ||
    s.processing.filesPending > 0 ||
    (!!job && (job.status === 'queued' || job.status === 'running'))
  )
}

export function useSummary(rfpId: string) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: summaryKey(rfpId),
    queryFn: async ({ signal }) => {
      const data = await apiFetch<SummaryOut>(`/rfps/${rfpId}/summary`, { signal })
      // When processing finishes, refresh the RFP (files, explainers, due date) once.
      const prev = qc.getQueryData<SummaryOut>(summaryKey(rfpId))
      if (prev && isBusy(prev) && !isBusy(data)) void qc.invalidateQueries({ queryKey: rfpKeys.detail(rfpId) })
      return data
    },
    // Poll while work is in progress; stop when idle.
    refetchInterval: (q) => (isBusy(q.state.data) ? 2500 : false),
  })
}

export function useRefreshSummary(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<SummaryOut>(`/rfps/${rfpId}/summary/refresh`, { method: 'POST' }),
    onSuccess: (data) => qc.setQueryData(summaryKey(rfpId), data),
  })
}

export function useReprocess(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<ProcessingOut>(`/rfps/${rfpId}/reprocess`, { method: 'POST' }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: summaryKey(rfpId) })
      void qc.invalidateQueries({ queryKey: rfpKeys.detail(rfpId) })
    },
  })
}

export function useSuggestExplainer(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (fileId: string) =>
      apiFetch<{ explainer: string }>(`/rfps/${rfpId}/files/${fileId}/explainer/suggest`, { method: 'POST' }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: rfpKeys.detail(rfpId) }),
  })
}

export function usePage(rfpId: string, fileId: string | null, page: number) {
  return useQuery({
    queryKey: ['rfps', 'page', rfpId, fileId, page],
    queryFn: ({ signal }) => apiFetch<PageOut>(`/rfps/${rfpId}/files/${fileId}/pages/${page}`, { signal }),
    enabled: !!fileId && page > 0,
    staleTime: 5 * 60_000,
  })
}
