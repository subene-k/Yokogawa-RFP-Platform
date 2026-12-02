import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/api/client'
import type { CriteriaIn, CriteriaSet, Impact, Scorecard, ScorecardIn, WinLoss } from '@/api/types'

/** Phase 10 API hooks: RFP Eval Instructions, bid-fit scorecard, analytics. */
export const evalKeys = {
  criteria: (domain: string) => ['eval-criteria', domain] as const,
  versions: (domain: string) => ['eval-criteria', domain, 'versions'] as const,
  scorecard: (rfpId: string) => ['scorecard', rfpId] as const,
}

export const useCriteria = (domain: string) =>
  useQuery({
    queryKey: evalKeys.criteria(domain),
    queryFn: ({ signal }) => apiFetch<CriteriaSet>(`/eval-criteria?domain=${encodeURIComponent(domain)}`, { signal }),
    enabled: !!domain,
  })

export const useCriteriaVersions = (domain: string) =>
  useQuery({
    queryKey: evalKeys.versions(domain),
    queryFn: ({ signal }) => apiFetch<CriteriaSet[]>(`/eval-criteria/versions?domain=${encodeURIComponent(domain)}`, { signal }),
    enabled: !!domain,
  })

export function useSaveCriteria(domain: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: CriteriaIn) => apiFetch<CriteriaSet>(`/eval-criteria?domain=${encodeURIComponent(domain)}`, { method: 'PUT', body }),
    onSuccess: (data) => {
      qc.setQueryData(evalKeys.criteria(domain), data)
      void qc.invalidateQueries({ queryKey: ['eval-criteria', domain] })
      void qc.invalidateQueries({ queryKey: ['scorecard'] })
    },
  })
}

export const useScorecard = (rfpId: string) =>
  useQuery({ queryKey: evalKeys.scorecard(rfpId), queryFn: ({ signal }) => apiFetch<Scorecard>(`/rfps/${rfpId}/scorecard`, { signal }) })

export function useSaveScorecard(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: ScorecardIn) => apiFetch<Scorecard>(`/rfps/${rfpId}/scorecard`, { method: 'PUT', body }),
    onSuccess: (data) => qc.setQueryData(evalKeys.scorecard(rfpId), data),
  })
}

export function useSuggestScorecard(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<Scorecard>(`/rfps/${rfpId}/scorecard/suggest`, { method: 'POST' }),
    onSuccess: (data) => qc.setQueryData(evalKeys.scorecard(rfpId), data),
  })
}

const qs = (days: number, domain: string) => `days=${days}${domain ? `&domain=${encodeURIComponent(domain)}` : ''}`

export const useImpact = (days: number, domain: string) =>
  useQuery({ queryKey: ['analytics', 'usage', days, domain], queryFn: ({ signal }) => apiFetch<Impact>(`/analytics/usage?${qs(days, domain)}`, { signal }) })

export const useWinLoss = (days: number, domain: string) =>
  useQuery({ queryKey: ['analytics', 'win-loss', days, domain], queryFn: ({ signal }) => apiFetch<WinLoss>(`/analytics/win-loss?${qs(days, domain)}`, { signal }) })
