/**
 * Thin fetch wrapper for the platform API.
 * - Sends the session cookie (same-origin via the Vite proxy / reverse proxy).
 * - Adds the anti-forgery header required by the backend on unsafe methods.
 * - Turns RFC 9457 problem+json responses into ApiError.
 */

export interface Problem {
  type?: string
  title: string
  status: number
  detail: string
  code: string
  requestId?: string | null
  errors?: { loc: string[]; msg: string; type: string }[]
  [key: string]: unknown
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly problem: Problem

  constructor(problem: Problem) {
    super(problem.detail || problem.title)
    this.name = 'ApiError'
    this.status = problem.status
    this.code = problem.code
    this.problem = problem
  }

  /** Field-level validation messages keyed by the last path segment (e.g. "email"). */
  fieldErrors(): Record<string, string> {
    const out: Record<string, string> = {}
    for (const e of this.problem.errors ?? []) {
      const key = e.loc[e.loc.length - 1]
      if (key && !out[key]) out[key] = e.msg.replace(/^Value error, /, '')
    }
    return out
  }
}

export const API_BASE = '/api/v1'

type Unauthorised = () => void
let onUnauthorised: Unauthorised | null = null

/** Registered by the auth provider: called when a request returns 401 so the app can show the login page. */
export function setUnauthorisedHandler(handler: Unauthorised | null): void {
  onUnauthorised = handler
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  /** Array values are sent as repeated parameters (?domain=DES&domain=RSBM). */
  query?: Record<string, string | number | boolean | string[] | undefined | null>
  ifMatch?: number
  signal?: AbortSignal
  /** Skip the global 401 handler (used by the login page itself). */
  silent401?: boolean
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(query ?? {})) {
    if (Array.isArray(v)) for (const item of v) qs.append(k, item)
    else if (v !== undefined && v !== null && v !== '') qs.set(k, String(v))
  }
  const s = qs.toString()
  return `${API_BASE}${path}${s ? `?${s}` : ''}`
}

/** Multipart upload (files). The browser sets the multipart boundary; we add the anti-forgery header. */
export async function apiUpload<T>(path: string, form: FormData, method: 'POST' | 'PUT' = 'POST'): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method,
      headers: { Accept: 'application/json', 'X-Requested-With': 'yrfp' },
      credentials: 'same-origin',
      body: form,
    })
  } catch {
    throw new ApiError({ title: 'Network error', status: 0, detail: 'The upload could not reach the server.', code: 'network_error' })
  }
  const data: unknown = await res.json().catch(() => null)
  if (!res.ok) {
    if (res.status === 401) onUnauthorised?.()
    const problem: Problem =
      data && typeof data === 'object' && 'code' in data
        ? (data as Problem)
        : { title: res.statusText || 'Error', status: res.status, detail: res.statusText || 'Upload failed', code: 'http_error' }
    throw new ApiError(problem)
  }
  return data as T
}

export async function apiFetch<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const method = opts.method ?? 'GET'
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (method !== 'GET') headers['X-Requested-With'] = 'yrfp'
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  if (opts.ifMatch !== undefined) headers['If-Match'] = String(opts.ifMatch)

  let res: Response
  try {
    res = await fetch(buildUrl(path, opts.query), {
      method,
      headers,
      credentials: 'same-origin',
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
    })
  } catch {
    throw new ApiError({
      title: 'Network error',
      status: 0,
      detail: 'The server could not be reached. Check your connection and try again.',
      code: 'network_error',
    })
  }

  if (res.status === 204) return undefined as T
  const isJson = (res.headers.get('content-type') ?? '').includes('json')
  const data: unknown = isJson ? await res.json().catch(() => null) : null

  if (!res.ok) {
    const problem: Problem =
      data && typeof data === 'object' && 'code' in data
        ? (data as Problem)
        : { title: res.statusText || 'Error', status: res.status, detail: res.statusText || 'Request failed', code: 'http_error' }
    if (res.status === 401 && !opts.silent401) onUnauthorised?.()
    throw new ApiError(problem)
  }
  return data as T
}
