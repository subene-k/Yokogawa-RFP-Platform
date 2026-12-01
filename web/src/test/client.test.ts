import { describe, expect, it, vi } from 'vitest'

import { ApiError, apiFetch, setUnauthorisedHandler } from '@/api/client'

function mockFetch(status: number, body: unknown, contentType = 'application/json') {
  return vi.spyOn(globalThis, 'fetch').mockResolvedValue(
    new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { 'content-type': contentType } }),
  )
}

describe('apiFetch', () => {
  it('sends the anti-forgery header and If-Match on unsafe requests', async () => {
    const spy = mockFetch(200, { ok: true })
    await apiFetch('/users/1', { method: 'PATCH', body: { role: 'admin' }, ifMatch: 3 })
    const [url, init] = spy.mock.calls[0]!
    expect(url).toBe('/api/v1/users/1')
    const headers = init!.headers as Record<string, string>
    expect(headers['X-Requested-With']).toBe('yrfp')
    expect(headers['If-Match']).toBe('3')
    expect(init!.credentials).toBe('same-origin')
  })

  it('omits the anti-forgery header on GET and builds the query string', async () => {
    const spy = mockFetch(200, [])
    await apiFetch('/users', { query: { q: 'ada', page: 2, empty: '', none: undefined } })
    const [url, init] = spy.mock.calls[0]!
    expect(url).toBe('/api/v1/users?q=ada&page=2')
    expect((init!.headers as Record<string, string>)['X-Requested-With']).toBeUndefined()
  })

  it('turns problem+json into ApiError with field errors', async () => {
    mockFetch(422, {
      title: 'Validation failed', status: 422, detail: 'One or more fields are invalid.', code: 'validation_error',
      errors: [{ loc: ['body', 'email'], msg: 'value is not a valid email address', type: 'value_error' }],
    }, 'application/problem+json')
    const err = await apiFetch('/users', { method: 'POST', body: {} }).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).code).toBe('validation_error')
    expect((err as ApiError).fieldErrors()).toEqual({ email: 'value is not a valid email address' })
  })

  it('calls the unauthorised handler on 401 unless silent', async () => {
    const handler = vi.fn()
    setUnauthorisedHandler(handler)
    mockFetch(401, { title: 'x', status: 401, detail: 'x', code: 'unauthenticated' })
    await expect(apiFetch('/auth/me')).rejects.toBeInstanceOf(ApiError)
    expect(handler).toHaveBeenCalledTimes(1)
    mockFetch(401, { title: 'x', status: 401, detail: 'x', code: 'unauthenticated' })
    await expect(apiFetch('/auth/me', { silent401: true })).rejects.toBeInstanceOf(ApiError)
    expect(handler).toHaveBeenCalledTimes(1)
    setUnauthorisedHandler(null)
  })

  it('reports network failures as ApiError', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'))
    const err = (await apiFetch('/x').catch((e: unknown) => e)) as ApiError
    expect(err.code).toBe('network_error')
  })

  it('returns undefined for 204', async () => {
    mockFetch(204, null)
    await expect(apiFetch('/auth/logout', { method: 'POST' })).resolves.toBeUndefined()
  })
})
