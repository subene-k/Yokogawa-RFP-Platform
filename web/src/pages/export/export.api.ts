import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { API_BASE, ApiError, apiFetch, apiUpload, type Problem } from '@/api/client'
import type {
  ExportOptions,
  ExportReadiness,
  ExportRequest,
  ExportTemplate,
  ExportVersion,
  OutlineItem,
  TemplateManifest,
  TemplateManifestIn,
} from '@/api/types'

export const exportKeys = {
  templates: (archived: boolean) => ['export-templates', archived] as const,
  template: (id: string) => ['export-template', id] as const,
  manifest: (id: string) => ['export-template', id, 'manifest'] as const,
  versions: (id: string) => ['export-template', id, 'versions'] as const,
  preview: (id: string) => ['export-template', id, 'preview'] as const,
  options: (rfpId: string) => ['exports', rfpId, 'options'] as const,
  history: (rfpId: string) => ['exports', rfpId, 'history'] as const,
  exportPreview: (id: string) => ['export', id, 'preview'] as const,
}

export const FILL_MODE_LABEL: Record<string, string> = {
  synthesise: 'Write from answers (AI)',
  keep: 'Keep as is',
  placeholders_only: 'Placeholders only',
  responses: 'Requirement responses go here',
}

export const TEMPLATE_STATUS: Record<string, { label: string; tone: 'success' | 'warning' | 'danger' | 'neutral' }> = {
  needs_review: { label: 'Needs review', tone: 'warning' },
  ready: { label: 'Ready', tone: 'success' },
  failed: { label: 'Failed', tone: 'danger' },
  unsupported: { label: 'Format not supported', tone: 'danger' },
}

// ------------------------------------------------------------------------------------------- templates

export function useTemplates(includeArchived = false) {
  return useQuery({
    queryKey: exportKeys.templates(includeArchived),
    queryFn: ({ signal }) =>
      apiFetch<ExportTemplate[]>(`/export-templates${includeArchived ? '?includeArchived=true' : ''}`, { signal }),
  })
}

export function useManifest(id: string | null) {
  return useQuery({
    queryKey: exportKeys.manifest(id ?? ''),
    queryFn: ({ signal }) => apiFetch<TemplateManifest>(`/export-templates/${id}/manifest`, { signal }),
    enabled: !!id,
    // AI guidance (on demand) arrives a few seconds after it is requested.
    refetchInterval: (q) => (q.state.data?.template.status === 'needs_review' && q.state.dataUpdateCount < 6 ? 4000 : false),
  })
}

export function useTemplateVersions(id: string | null) {
  return useQuery({
    queryKey: exportKeys.versions(id ?? ''),
    queryFn: ({ signal }) => apiFetch<ExportTemplate[]>(`/export-templates/${id}/versions`, { signal }),
    enabled: !!id,
  })
}

export function useTemplatePreview(id: string | null) {
  return useQuery({
    queryKey: exportKeys.preview(id ?? ''),
    queryFn: ({ signal }) => apiFetch<OutlineItem[]>(`/export-templates/${id}/preview`, { signal }),
    enabled: !!id,
  })
}

function useInvalidateTemplates() {
  const qc = useQueryClient()
  return () => {
    void qc.invalidateQueries({ queryKey: ['export-templates'] })
    void qc.invalidateQueries({ queryKey: ['export-template'] })
    void qc.invalidateQueries({ queryKey: ['exports'] })
  }
}

export interface TemplateUpload {
  file: File
  name: string
  description?: string
  businessDomain: string
  proposalTypeCodes: string[]
  isShared: boolean
  depth: number
}

export function useUploadTemplate() {
  const done = useInvalidateTemplates()
  return useMutation({
    mutationFn: ({ file, ...meta }: TemplateUpload) => {
      const form = new FormData()
      form.append('data', JSON.stringify(meta))
      form.append('file', file)
      return apiUpload<ExportTemplate>('/export-templates', form)
    },
    onSettled: done,
  })
}

export function useUploadVersion(id: string) {
  const done = useInvalidateTemplates()
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      return apiUpload<ExportTemplate>(`/export-templates/${id}/versions`, form)
    },
    onSettled: done,
  })
}

export function useSaveManifest(id: string) {
  const done = useInvalidateTemplates()
  return useMutation({
    mutationFn: (body: TemplateManifestIn) => apiFetch<TemplateManifest>(`/export-templates/${id}/manifest`, { method: 'PUT', body }),
    onSettled: done,
  })
}

export function useTemplateAction(id: string) {
  const done = useInvalidateTemplates()
  return useMutation({
    mutationFn: (a: { kind: 'reanalyse' } | { kind: 'activate' } | { kind: 'suggest-guidance' } | { kind: 'default' | 'archive'; value: boolean }) => {
      if (a.kind === 'reanalyse') return apiFetch<unknown>(`/export-templates/${id}/reanalyse`, { method: 'POST' })
      if (a.kind === 'activate') return apiFetch<unknown>(`/export-templates/${id}/activate`, { method: 'POST' })
      if (a.kind === 'suggest-guidance') return apiFetch<unknown>(`/export-templates/${id}/suggest-guidance`, { method: 'POST' })
      return apiFetch<unknown>(`/export-templates/${id}/${a.kind}`, { method: 'POST', body: { value: a.value } })
    },
    onSettled: done,
  })
}

// ------------------------------------------------------------------------------------------- exports

export function useExportOptions(rfpId: string) {
  return useQuery({
    queryKey: exportKeys.options(rfpId),
    queryFn: ({ signal }) => apiFetch<ExportOptions>(`/rfps/${rfpId}/export/options`, { signal }),
  })
}

export function useReadiness(rfpId: string, req: ExportRequest | null) {
  return useQuery({
    queryKey: ['exports', rfpId, 'readiness', req],
    queryFn: ({ signal }) => apiFetch<ExportReadiness>(`/rfps/${rfpId}/export/readiness`, { method: 'POST', body: req, signal }),
    enabled: !!req,
  })
}

// The DOCX is ready before the PDF: keep refreshing while the PDF is still being made.
const busy = (e: ExportVersion) => e.status === 'queued' || e.status === 'rendering' || e.pdfStatus === 'pending'

export function useExportHistory(rfpId: string) {
  return useQuery({
    queryKey: exportKeys.history(rfpId),
    queryFn: ({ signal }) => apiFetch<ExportVersion[]>(`/rfps/${rfpId}/exports`, { signal }),
    refetchInterval: (q) => (q.state.data?.some(busy) ? 2500 : false),
  })
}

export function useExportPreview(id: string | null) {
  return useQuery({
    queryKey: exportKeys.exportPreview(id ?? ''),
    queryFn: ({ signal }) => apiFetch<OutlineItem[]>(`/exports/${id}/preview`, { signal }),
    enabled: !!id,
  })
}

function useInvalidateExports(rfpId: string) {
  const qc = useQueryClient()
  return () => void qc.invalidateQueries({ queryKey: ['exports', rfpId] })
}

export function useCreateExport(rfpId: string) {
  const done = useInvalidateExports(rfpId)
  return useMutation({
    mutationFn: (body: ExportRequest) => apiFetch<ExportVersion>(`/rfps/${rfpId}/exports`, { method: 'POST', body }),
    onSettled: done,
  })
}

export function useExportAction(rfpId: string) {
  const done = useInvalidateExports(rfpId)
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (
      a:
        | { kind: 'delete'; id: string }
        | { kind: 'publish'; id: string; name?: string }
        | { kind: 'regenerate'; id: string; reason?: string },
    ) => {
      if (a.kind === 'delete') return apiFetch<unknown>(`/exports/${a.id}`, { method: 'DELETE' })
      if (a.kind === 'publish') return apiFetch<unknown>(`/exports/${a.id}/publish`, { method: 'POST', body: { name: a.name ?? null } })
      return apiFetch<unknown>(`/exports/${a.id}/regenerate`, {
        method: 'POST',
        body: { override: a.reason ? { reason: a.reason } : null },
      })
    },
    onSettled: () => {
      done()
      void qc.invalidateQueries({ queryKey: ['library'] })
    },
  })
}

/** Download a file from the API (cookie session) and hand it to the browser with its server-side name. */
export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  const res = await fetch(`${API_BASE}${path}`, { credentials: 'same-origin' })
  if (!res.ok) {
    let problem: Problem
    try {
      problem = (await res.json()) as Problem
    } catch {
      problem = { title: 'Download failed', status: res.status, detail: `Download failed (${res.status}).`, code: 'download_failed' }
    }
    throw new ApiError(problem)
  }
  const blob = await res.blob()
  const match = /filename\*=UTF-8''([^;]+)/.exec(res.headers.get('content-disposition') ?? '')
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = match?.[1] ? decodeURIComponent(match[1]) : fallbackName
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}
