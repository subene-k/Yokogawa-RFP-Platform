import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { apiUpload } from '@/api/client'
import { FileDropzone } from '@/components/rfp/FileDropzone'
import { RfpStatusBadge } from '@/components/rfp/RfpBadges'
import { daysUntil, dueLabel, formatBytes, fromLocalInput, toLocalInput } from '@/lib/rfp'

describe('rfp formatting', () => {
  it('formats sizes', () => {
    expect(formatBytes(500)).toBe('500 B')
    expect(formatBytes(1536)).toBe('1.5 KB')
    expect(formatBytes(25 * 1024 * 1024)).toBe('25 MB')
  })

  it('computes calendar days until a deadline', () => {
    const now = new Date(2026, 11, 1, 23, 0)
    expect(daysUntil(new Date(2026, 11, 2, 1, 0).toISOString(), now)).toBe(1)
    expect(daysUntil(new Date(2026, 10, 29, 12, 0).toISOString(), now)).toBe(-2)
    expect(daysUntil(null, now)).toBeNull()
    expect(dueLabel(new Date(2026, 10, 29).toISOString(), now)).toEqual({ text: '2d overdue', tone: 'danger' })
    expect(dueLabel(new Date(2026, 11, 1, 8).toISOString(), now)?.text).toBe('Due today')
    expect(dueLabel(new Date(2026, 11, 20).toISOString(), now)?.tone).toBe('neutral')
  })

  it('round-trips datetime-local values', () => {
    const iso = fromLocalInput('2026-12-15T17:30')!
    expect(toLocalInput(iso)).toBe('2026-12-15T17:30')
    expect(fromLocalInput('')).toBeNull()
  })

  it('renders status and outcome badges', () => {
    render(<RfpStatusBadge status="submitted" outcome="won" />)
    expect(screen.getByText('Submitted')).toBeInTheDocument()
    expect(screen.getByText('Won')).toBeInTheDocument()
  })
})

describe('FileDropzone', () => {
  function Harness() {
    const [files, setFiles] = useState<File[]>([])
    return <FileDropzone files={files} onChange={setFiles} />
  }

  it('adds files, ignores exact duplicates and removes files', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    const input = screen.getByLabelText(/click to browse/i)
    const a = new File(['%PDF-1.4'], 'spec.pdf', { type: 'application/pdf' })
    const b = new File(['hello'], 'notes.txt', { type: 'text/plain' })
    await user.upload(input, [a, b])
    await user.upload(input, [a])
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
    await user.click(screen.getByRole('button', { name: 'Remove spec.pdf' }))
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    expect(screen.getByText('notes.txt')).toBeInTheDocument()
  })
})

describe('apiUpload', () => {
  it('posts multipart with the anti-forgery header and no manual content type', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), { status: 201, headers: { 'content-type': 'application/json' } }),
    )
    const form = new FormData()
    form.append('data', '{}')
    await apiUpload('/rfps', form)
    const [url, init] = spy.mock.calls[0]!
    const headers = init!.headers as Record<string, string>
    expect(url).toBe('/api/v1/rfps')
    expect(headers['X-Requested-With']).toBe('yrfp')
    expect(headers['Content-Type']).toBeUndefined()
    expect(init!.body).toBe(form)
  })
})
