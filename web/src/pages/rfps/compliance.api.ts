import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { API_BASE, ApiError, apiFetch, apiUpload, type Problem } from '@/api/client'
import type {
  ComplianceOverview,
  ComplianceRow,
  ComplianceRowPatch,
  ComplianceRun,
  ComplianceVocabulary,
  ComplianceVocabularyIn,
  ComplianceVocabularyPatch,
  EvidenceSummary,
  SectionCompliance,
  SectionEvidence,
} from '@/api/types'

export const complianceKeys = {
  rfp: (rfpId: string) => ['compliance', rfpId] as const,
  evidenceSummary: (rfpId: string) => ['compliance', rfpId, 'evidence'] as const,
  section: (sid: string) => ['section', sid, 'compliance'] as const,
  evidence: (sid: string) => ['section', sid, 'evidence'] as const,
  vocabularies: (all: boolean) => ['compliance-vocabularies', all] as const,
}

export const AI_STATUS_LABEL: Record<string, string> = {
  fully_compliant: 'Fully compliant',
  partially_compliant: 'Partially compliant',
  non_compliant: 'Non-compliant',
  missing: 'Missing',
  requires_manual_check: 'Manual check',
  not_applicable: 'Not applicable',
}
export const AI_STATUS_TONE: Record<string, 'success' | 'warning' | 'danger' | 'neutral' | 'info'> = {
  fully_compliant: 'success',
  partially_compliant: 'warning',
  non_compliant: 'danger',
  missing: 'danger',
  requires_manual_check: 'info',
  not_applicable: 'neutral',
}
export const VERIFICATION_LABEL: Record<string, string> = {
  pending_verification: 'Pending verification',
  verified: 'Verified',
  rejected: 'Rejected',
}

const running = (r: ComplianceRun | null | undefined) => r?.status === 'running'

/** Compliance matrix, stats and the latest run; polls while an assessment is running. */
export function useCompliance(rfpId: string) {
  return useQuery({
    queryKey: complianceKeys.rfp(rfpId),
    queryFn: ({ signal }) => apiFetch<ComplianceOverview>(`/rfps/${rfpId}/compliance`, { signal }),
    refetchInterval: (q) => (running(q.state.data?.run) ? 2500 : false),
  })
}

function useInvalidate(rfpId?: string, sectionId?: string) {
  const qc = useQueryClient()
  return () => {
    if (rfpId) void qc.invalidateQueries({ queryKey: ['compliance', rfpId] })
    if (sectionId) {
      void qc.invalidateQueries({ queryKey: complianceKeys.section(sectionId) })
      void qc.invalidateQueries({ queryKey: complianceKeys.evidence(sectionId) })
    }
  }
}

export function useAssessAll(rfpId: string) {
  const done = useInvalidate(rfpId)
  return useMutation({
    mutationFn: (overrideReason?: string) =>
      apiFetch<ComplianceRun>(`/rfps/${rfpId}/compliance/assess`, { method: 'POST', body: { overrideReason: overrideReason ?? null } }),
    onSettled: done,
  })
}

export function useAssessSection(rfpId: string, sectionId: string) {
  const done = useInvalidate(rfpId, sectionId)
  return useMutation({
    mutationFn: () => apiFetch<ComplianceRun>(`/sections/${sectionId}/compliance/assess`, { method: 'POST' }),
    onSettled: done,
  })
}

export function useUpdateRow(rfpId: string, sectionId: string) {
  const done = useInvalidate(rfpId, sectionId)
  return useMutation({
    mutationFn: (body: Partial<ComplianceRowPatch>) => apiFetch<ComplianceRow>(`/sections/${sectionId}/compliance`, { method: 'PATCH', body }),
    onSettled: done,
  })
}

export function useVerifyRow(rfpId: string, sectionId: string) {
  const done = useInvalidate(rfpId, sectionId)
  return useMutation({
    mutationFn: (body: { decision: 'verified' | 'rejected'; comment?: string | null }) =>
      apiFetch<ComplianceRow>(`/sections/${sectionId}/compliance/verify`, { method: 'POST', body }),
    onSettled: done,
  })
}

export function useChooseVocabulary(rfpId: string) {
  const done = useInvalidate(rfpId)
  return useMutation({
    mutationFn: (vocabularyId: string) => apiFetch<void>(`/rfps/${rfpId}/compliance/vocabulary`, { method: 'PUT', body: { vocabularyId } }),
    onSettled: done,
  })
}

export const useSectionCompliance = (sectionId: string, enabled = true) =>
  useQuery({
    queryKey: complianceKeys.section(sectionId),
    queryFn: ({ signal }) => apiFetch<SectionCompliance>(`/sections/${sectionId}/compliance`, { signal }),
    enabled,
    refetchInterval: (q) => (q.state.data?.running ? 2500 : false),
  })

export const useSectionEvidence = (sectionId: string) =>
  useQuery({
    queryKey: complianceKeys.evidence(sectionId),
    queryFn: ({ signal }) => apiFetch<SectionEvidence>(`/sections/${sectionId}/evidence`, { signal }),
  })

export const useEvidenceSummary = (rfpId: string) =>
  useQuery({
    queryKey: complianceKeys.evidenceSummary(rfpId),
    queryFn: ({ signal }) => apiFetch<EvidenceSummary>(`/rfps/${rfpId}/evidence`, { signal }),
  })

export type EvidenceAction =
  | { kind: 'link'; libraryItemId: string; note?: string }
  | { kind: 'upload'; file: File; note?: string }
  | { kind: 'remove'; evidenceId: string }
  | { kind: 'required'; required: boolean | null }

export function useEvidenceAction(rfpId: string, sectionId: string) {
  const done = useInvalidate(rfpId, sectionId)
  return useMutation({
    mutationFn: (a: EvidenceAction) => {
      const base = `/sections/${sectionId}/evidence`
      switch (a.kind) {
        case 'link':
          return apiFetch<SectionEvidence>(`${base}/library`, { method: 'POST', body: { libraryItemId: a.libraryItemId, note: a.note ?? null } })
        case 'upload': {
          const form = new FormData()
          form.append('file', a.file, a.file.name)
          if (a.note) form.append('note', a.note)
          return apiUpload<SectionEvidence>(`${base}/files`, form)
        }
        case 'remove':
          return apiFetch<SectionEvidence>(`${base}/${a.evidenceId}`, { method: 'DELETE' })
        case 'required':
          return apiFetch<SectionEvidence>(`/sections/${sectionId}/evidence-required`, { method: 'PUT', body: { required: a.required } })
      }
    },
    onSettled: done,
  })
}

export const evidenceDownloadUrl = (evidenceId: string) => `${API_BASE}/evidence/${evidenceId}/download`

export const useVocabularies = (includeInactive = false) =>
  useQuery({
    queryKey: complianceKeys.vocabularies(includeInactive),
    queryFn: ({ signal }) =>
      apiFetch<ComplianceVocabulary[]>('/compliance/vocabularies', { signal, query: { includeInactive: includeInactive || undefined } }),
  })

export function useVocabularyMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (a: { id?: string; create?: ComplianceVocabularyIn; patch?: ComplianceVocabularyPatch }) =>
      a.id
        ? apiFetch<ComplianceVocabulary>(`/compliance/vocabularies/${a.id}`, { method: 'PATCH', body: a.patch })
        : apiFetch<ComplianceVocabulary>('/compliance/vocabularies', { method: 'POST', body: a.create }),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['compliance-vocabularies'] })
      void qc.invalidateQueries({ queryKey: ['compliance'] })
    },
  })
}

/** Downloads the compliance matrix. Errors (e.g. codes with no equivalent in the chosen vocabulary) are thrown as
 * ApiError so the page can show the server's message instead of saving an error file. */
export async function downloadComplianceMatrix(
  rfpId: string,
  opts: { format: 'xlsx' | 'docx'; vocabularyId?: string; internal?: boolean },
): Promise<{ unverified: number }> {
  const q = new URLSearchParams({ format: opts.format })
  if (opts.vocabularyId) q.set('vocabulary', opts.vocabularyId)
  if (opts.internal) q.set('internal', 'true')
  const res = await fetch(`${API_BASE}/rfps/${rfpId}/compliance/export?${q.toString()}`, { credentials: 'same-origin' })
  if (!res.ok) {
    let problem: Problem
    try {
      problem = (await res.json()) as Problem
    } catch {
      problem = { title: 'Export failed', status: res.status, detail: `Export failed (${res.status}).`, code: 'export_failed' }
    }
    throw new ApiError(problem)
  }
  const blob = await res.blob()
  const disposition = res.headers.get('content-disposition') ?? ''
  const match = /filename\*=UTF-8''([^;]+)/.exec(disposition)
  const name = match?.[1] ? decodeURIComponent(match[1]) : `compliance.${opts.format}`
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
  return { unverified: Number(res.headers.get('x-unverified-rows') ?? '0') }
}
