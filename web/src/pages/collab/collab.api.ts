import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/api/client'
import type { Assignments, AuditEvent, NotificationPreferences, NotificationPreferencesIn, Notifications, Page, ReviewHistoryItem } from '@/api/types'

export interface AssignmentFilters {
  domain: string
  rfpId: string
  assignee: string
  customer: string
  role: string
  overdue: boolean
}

export const collabKeys = {
  assignments: (f: AssignmentFilters) => ['assignments', f] as const,
  notifications: ['notifications'] as const,
  reviews: (rfpId: string) => ['rfp', rfpId, 'reviews'] as const,
  audit: (f: AuditFilters) => ['audit', f] as const,
}

export const useAssignments = (f: AssignmentFilters) =>
  useQuery({
    queryKey: collabKeys.assignments(f),
    queryFn: ({ signal }) =>
      apiFetch<Assignments>('/assignments', {
        signal,
        query: {
          domain: f.domain || undefined,
          rfpId: f.rfpId || undefined,
          assignee: f.assignee || undefined,
          customer: f.customer || undefined,
          role: f.role || undefined,
          overdue: f.overdue || undefined,
        },
      }),
    placeholderData: keepPreviousData,
  })

export function useReassign() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { rfpId: string; fromUserId: string; toUserId: string; sectionIds?: string[] | null }) =>
      apiFetch<{ moved: number }>('/assignments/reassign', { method: 'POST', body }),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['assignments'] })
      void qc.invalidateQueries({ queryKey: ['requirements'] })
      void qc.invalidateQueries({ queryKey: ['section'] })
    },
  })
}

export function useRequestReview(sectionId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { userId: string; message?: string | null }) =>
      apiFetch<void>(`/sections/${sectionId}/request-review`, { method: 'POST', body }),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['section', sectionId] })
      void qc.invalidateQueries({ queryKey: ['assignments'] })
    },
  })
}

export const useReviewHistory = (rfpId: string) =>
  useQuery({
    queryKey: collabKeys.reviews(rfpId),
    queryFn: ({ signal }) => apiFetch<ReviewHistoryItem[]>(`/rfps/${rfpId}/reviews`, { signal }),
  })

/** The bell polls every 30 s (and when the window regains focus). */
export const useNotifications = () =>
  useQuery({
    queryKey: collabKeys.notifications,
    queryFn: ({ signal }) => apiFetch<Notifications>('/notifications', { signal, query: { limit: 30 } }),
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
    staleTime: 10_000,
  })

export function useMarkRead() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { ids?: string[]; all?: boolean }) => apiFetch<{ marked: number }>('/notifications/read', { method: 'POST', body }),
    onSettled: () => void qc.invalidateQueries({ queryKey: collabKeys.notifications }),
  })
}

const PREFS_KEY = ['notifications', 'preferences'] as const

export const useNotificationPreferences = (enabled = true) =>
  useQuery({
    queryKey: PREFS_KEY,
    queryFn: ({ signal }) => apiFetch<NotificationPreferences>('/notifications/preferences', { signal }),
    enabled,
  })

export function useSaveNotificationPreferences() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: NotificationPreferencesIn) =>
      apiFetch<NotificationPreferences>('/notifications/preferences', { method: 'PUT', body }),
    onSuccess: (data) => qc.setQueryData(PREFS_KEY, data),
  })
}

export interface AuditFilters {
  action: string
  entityType: string
  actor: string
  domain: string
  from: string
  to: string
  page: number
}

const auditQuery = (f: AuditFilters) => ({
  action: f.action || undefined,
  entityType: f.entityType || undefined,
  actor: f.actor || undefined,
  domain: f.domain || undefined,
  from: f.from || undefined,
  to: f.to || undefined,
})

export const useAudit = (f: AuditFilters) =>
  useQuery({
    queryKey: collabKeys.audit(f),
    queryFn: ({ signal }) => apiFetch<Page<AuditEvent>>('/audit', { signal, query: { ...auditQuery(f), page: f.page, pageSize: 50 } }),
    placeholderData: keepPreviousData,
  })

export const useAuditActions = () =>
  useQuery({ queryKey: ['audit', 'actions'], queryFn: ({ signal }) => apiFetch<string[]>('/audit/actions', { signal }) })

export function auditCsvUrl(f: AuditFilters): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(auditQuery(f))) if (v) q.set(k, v)
  return `/api/v1/audit/export.csv${q.toString() ? `?${q.toString()}` : ''}`
}
