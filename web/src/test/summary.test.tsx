import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { SummaryOut } from '@/api/types'
import { CitationChips, SourceViewerProvider } from '@/components/rfp/Citations'
import { isBusy } from '@/pages/rfps/summary.api'

const base: SummaryOut = {
  status: 'ready',
  aiEnabled: true,
  data: null,
  error: null,
  model: 'claude-opus-5-5',
  provider: 'anthropic',
  generatedAt: '2026-12-01T10:00:00Z',
  truncated: false,
  droppedCitations: 0,
  processing: { filesTotal: 2, filesParsed: 2, filesPending: 0, filesFailed: 0, latestJob: null },
}

describe('isBusy', () => {
  it('is idle when everything is processed', () => {
    expect(isBusy(base)).toBe(false)
    expect(isBusy(undefined)).toBe(false)
  })
  it('is busy while files are pending, a job runs or a summary is generating', () => {
    expect(isBusy({ ...base, processing: { ...base.processing, filesPending: 1 } })).toBe(true)
    expect(isBusy({ ...base, status: 'running' })).toBe(true)
    expect(
      isBusy({
        ...base,
        processing: { ...base.processing, latestJob: { id: 'j', type: 'rfp_ingest', status: 'queued', progress: 0, error: null, createdAt: '' } },
      }),
    ).toBe(true)
  })
})

describe('CitationChips', () => {
  it('opens the cited page text', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({ fileId: 'f1', filename: 'Spec.pdf', pageNo: 3, pageCount: 9, label: 'Section 5', source: 'text', text: 'The system shall be fault tolerant.' }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      ),
    )
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <SourceViewerProvider rfpId="r1">
          <p>
            Fault tolerance required
            <CitationChips citations={[{ fileId: 'f1', filename: 'Spec.pdf', label: 'F1', page: 3 }]} />
          </p>
        </SourceViewerProvider>
      </QueryClientProvider>,
    )
    await userEvent.click(screen.getByRole('button', { name: 'Source: Spec.pdf, page 3' }))
    expect(await screen.findByText('The system shall be fault tolerant.')).toBeInTheDocument()
    expect(screen.getByRole('dialog', { name: /Spec\.pdf — page 3 of 9/ })).toBeInTheDocument()
    expect(vi.mocked(fetch).mock.calls[0]![0]).toBe('/api/v1/rfps/r1/files/f1/pages/3')
  })

  it('renders nothing without citations', () => {
    const { container } = render(<CitationChips citations={[]} />)
    expect(container).toBeEmptyDOMElement()
  })
})
