import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/api/client'
import type {
  ActivityOut,
  BulkAssignIn,
  CommentOut,
  ExtractionOut,
  FindingOut,
  SectionCreate,
  SectionDetail,
  SectionItem,
  SectionList,
  SectionUpdate,
} from '@/api/types'
import { rfpKeys } from './rfps.api'

export interface SectionFilters {
  preset: 'all' | 'my_open' | 'submitted' | 'approved'
  type: string
  status: string
  q: string
}

export const reqKeys = {
  all: (rfpId: string) => ['requirements', rfpId] as const,
  list: (rfpId: string, f?: SectionFilters) => ['requirements', rfpId, 'list', f ?? null] as const,
  findings: (rfpId: string) => ['requirements', rfpId, 'findings'] as const,
  section: (sid: string) => ['section', sid] as const,
  activity: (sid: string) => ['section', sid, 'activity'] as const,
}

export const extractionBusy = (e: ExtractionOut | undefined) => !!e && (e.status === 'pending' || e.status === 'running')

/** Requirement tree (flat, document order) with stats and extraction status. Polls while extraction runs. */
export function useSections(rfpId: string, filters?: SectionFilters, awaitingExtraction = false) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: reqKeys.list(rfpId, filters),
    queryFn: async ({ signal }) => {
      const data = await apiFetch<SectionList>(`/rfps/${rfpId}/sections`, {
        signal,
        query: filters
          ? { preset: filters.preset, type: filters.type || undefined, status: filters.status || undefined, q: filters.q || undefined }
          : undefined,
      })
      const prev = qc.getQueryData<SectionList>(reqKeys.list(rfpId, filters))
      if (prev && extractionBusy(prev.extraction) && !extractionBusy(data.extraction)) {
        void qc.invalidateQueries({ queryKey: rfpKeys.detail(rfpId) })
        void qc.invalidateQueries({ queryKey: reqKeys.findings(rfpId) })
      }
      return data
    },
    placeholderData: keepPreviousData,
    refetchInterval: (q) => {
      if (extractionBusy(q.state.data?.extraction)) return 2500
      // Automatic extraction starts once the tender files are processed: keep checking for a few minutes so the
      // tree appears without a reload (the page may open before the extraction run exists).
      const notStarted = !q.state.data?.extraction || q.state.data.extraction.status == null
      return awaitingExtraction && notStarted && q.state.dataUpdateCount < 100 ? 3000 : false
    },
  })
}

function useInvalidate(rfpId: string) {
  const qc = useQueryClient()
  return () => {
    void qc.invalidateQueries({ queryKey: reqKeys.all(rfpId) })
    void qc.invalidateQueries({ queryKey: ['section'] })
    void qc.invalidateQueries({ queryKey: rfpKeys.detail(rfpId) })
    // Answers, sections and assignments feed the compliance matrix and evidence overview (Phase 6).
    void qc.invalidateQueries({ queryKey: ['compliance', rfpId] })
  }
}

export function useExtract(rfpId: string) {
  const done = useInvalidate(rfpId)
  return useMutation({
    mutationFn: (fileIds: string[] = []) => apiFetch<ExtractionOut>(`/rfps/${rfpId}/extract`, { method: 'POST', body: { fileIds } }),
    onSuccess: done,
  })
}

export function useCreateSection(rfpId: string) {
  const done = useInvalidate(rfpId)
  return useMutation({
    mutationFn: (body: SectionCreate) => apiFetch<SectionItem>(`/rfps/${rfpId}/sections`, { method: 'POST', body }),
    onSuccess: done,
  })
}

export function useBulkAssign(rfpId: string) {
  const done = useInvalidate(rfpId)
  return useMutation({
    mutationFn: (body: BulkAssignIn) => apiFetch<{ updated: number }>(`/rfps/${rfpId}/sections/bulk-assign`, { method: 'POST', body }),
    onSuccess: done,
  })
}

export const useFindings = (rfpId: string, enabled: boolean) =>
  useQuery({
    queryKey: reqKeys.findings(rfpId),
    queryFn: ({ signal }) => apiFetch<FindingOut[]>(`/rfps/${rfpId}/extract-completeness`, { signal }),
    enabled,
  })

export function useFindingAction(rfpId: string) {
  const done = useInvalidate(rfpId)
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'add' | 'dismiss' }) =>
      apiFetch<unknown>(`/rfps/${rfpId}/findings/${id}/${action}`, { method: 'POST' }),
    onSuccess: done,
  })
}

export function useSnapshotAction(rfpId: string) {
  const done = useInvalidate(rfpId)
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'restore' | 'dismiss' }) =>
      apiFetch<unknown>(`/rfps/${rfpId}/sections/snapshot/${id}/${action}`, {
        method: 'POST',
        body: action === 'restore' ? {} : undefined,
      }),
    onSuccess: done,
  })
}

// ---- section detail

export const draftBusy = (status: string | null | undefined) => status === 'queued' || status === 'generating'

/** Section detail; polls while an AI draft is queued or being generated. */
export const useSection = (sid: string) =>
  useQuery({
    queryKey: reqKeys.section(sid),
    queryFn: ({ signal }) => apiFetch<SectionDetail>(`/sections/${sid}`, { signal }),
    refetchInterval: (q) => (draftBusy(q.state.data?.section.status) ? 2000 : false),
  })

export const useActivity = (sid: string, enabled: boolean) =>
  useQuery({
    queryKey: reqKeys.activity(sid),
    queryFn: ({ signal }) => apiFetch<ActivityOut[]>(`/sections/${sid}/audit`, { signal }),
    enabled,
  })

export type AssigneeRole = 'owner' | 'contributor' | 'reviewer'

export type SectionAction =
  | { kind: 'update'; body: SectionUpdate; version: number }
  | { kind: 'delete' }
  | { kind: 'target'; date: string | null }
  | { kind: 'assign'; userId: string; role: AssigneeRole }
  | { kind: 'unassign'; userId: string; role: string }
  | { kind: 'respond'; body: string; baseVersionNo: number | null }
  | { kind: 'promote'; responseId: string }
  | { kind: 'submit' }
  | { kind: 'approve'; comment?: string }
  | { kind: 'request_changes'; comment: string }
  | { kind: 'confirm' }
  | { kind: 'comment'; body: string }
  | { kind: 'resolve'; commentId: string }
  | { kind: 'draft' }
  | { kind: 'refine'; instruction: string }
  | { kind: 'seed'; chunkId: string }
  | { kind: 'publish'; name?: string }

function call(sid: string, a: SectionAction): Promise<unknown> {
  const base = `/sections/${sid}`
  switch (a.kind) {
    case 'update':
      return apiFetch(base, { method: 'PATCH', body: a.body, ifMatch: a.version })
    case 'delete':
      return apiFetch(base, { method: 'DELETE' })
    case 'target':
      return apiFetch(`${base}/target-date`, { method: 'PUT', body: { targetDate: a.date } })
    case 'assign':
      return apiFetch(`${base}/assignees`, { method: 'POST', body: { userId: a.userId, role: a.role } })
    case 'unassign':
      return apiFetch(`${base}/assignees/${a.userId}`, { method: 'DELETE', query: { role: a.role } })
    case 'respond':
      return apiFetch(`${base}/responses`, { method: 'POST', body: { body: a.body, baseVersionNo: a.baseVersionNo } })
    case 'promote':
      return apiFetch(`${base}/responses/${a.responseId}/promote`, { method: 'POST' })
    case 'submit':
      return apiFetch(`${base}/submit`, { method: 'POST' })
    case 'approve':
      return apiFetch(`${base}/approve`, { method: 'POST', body: { comment: a.comment ?? null } })
    case 'request_changes':
      return apiFetch(`${base}/request-changes`, { method: 'POST', body: { comment: a.comment } })
    case 'confirm':
      return apiFetch(`${base}/confirm`, { method: 'POST' })
    case 'comment':
      return apiFetch<CommentOut>(`${base}/comments`, { method: 'POST', body: { body: a.body } })
    case 'resolve':
      return apiFetch<CommentOut>(`${base}/comments/${a.commentId}/resolve`, { method: 'POST' })
    case 'draft':
      return apiFetch(`${base}/draft`, { method: 'POST' })
    case 'refine':
      return apiFetch(`${base}/refine`, { method: 'POST', body: { instruction: a.instruction } })
    case 'seed':
      return apiFetch(`${base}/responses/from-library`, { method: 'POST', body: { chunkId: a.chunkId } })
    case 'publish':
      return apiFetch(`${base}/publish`, { method: 'POST', body: { name: a.name ?? null } })
  }
}

/** Every section change; refreshes the section, the grid and the RFP header afterwards. */
export function useSectionAction(rfpId: string, sid: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (a: SectionAction) => call(sid, a),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['section', sid] })
      void qc.invalidateQueries({ queryKey: ['library'] })
      void qc.invalidateQueries({ queryKey: reqKeys.all(rfpId) })
      void qc.invalidateQueries({ queryKey: rfpKeys.detail(rfpId) })
      void qc.invalidateQueries({ queryKey: ['compliance', rfpId] })
    },
  })
}

export const ROLE_LABEL: Record<string, string> = {
  requirement: 'Requirement',
  informational: 'Informational',
  instruction: 'Instruction',
  evaluation_criteria: 'Evaluation criteria',
}

export const STATUS_LABEL: Record<string, string> = {
  pending: 'Pending',
  queued: 'Queued',
  generating: 'Generating',
  drafted: 'Drafted',
  submitted: 'Submitted',
  changes_requested: 'Changes requested',
  approved: 'Approved',
  acknowledged: 'Acknowledged',
  confirmed: 'Confirmed',
  failed: 'Failed',
}

export const STATUS_TONE: Record<string, 'neutral' | 'info' | 'success' | 'warning' | 'danger' | 'brand'> = {
  pending: 'neutral',
  drafted: 'info',
  submitted: 'brand',
  changes_requested: 'warning',
  approved: 'success',
  acknowledged: 'neutral',
  confirmed: 'success',
  failed: 'danger',
}

export const FORMAT_LABEL: Record<string, string> = {
  prose: 'Prose',
  yesno: 'Yes / No',
  grid: 'Grid',
  numeric: 'Numeric',
  upload: 'Upload',
  review: 'Review summary',
}

export const LEVEL_LABEL: Record<string, string> = { mandatory: 'Mandatory', good_to_have: 'Good to have' }

export const SECTION_TYPES = [
  'scope',
  'technical',
  'compliance',
  'commercial',
  'legal',
  'security',
  'quality',
  'safety',
  'delivery',
  'training',
  'support',
  'admin',
  'submission',
  'timeline',
  'pricing',
  'evidence',
  'other',
] as const

export const typeLabel = (t: string) => t.charAt(0).toUpperCase() + t.slice(1)
