import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createMemoryHistory, createRootRoute, createRouter, RouterProvider } from '@tanstack/react-router'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { RfpDetail, SectionItem, SectionList } from '@/api/types'
import { ToastProvider } from '@/components/ui/Toast'
import { extractionBusy } from '@/pages/rfps/requirements.api'
import { RequirementsTab } from '@/pages/rfps/RequirementsTab'
import { groupIds, selectableLeaves, sortedAssignees, visibleRows } from '@/pages/rfps/requirementsTree'

// The router's scroll restoration calls window.scrollTo, which jsdom does not implement.
window.scrollTo = vi.fn() as unknown as typeof window.scrollTo

function item(id: string, parentId: string | null, kind: 'group' | 'leaf', over: Partial<SectionItem> = {}): SectionItem {
  return {
    id,
    parentId,
    path: id,
    number: null,
    depth: parentId ? 1 : 0,
    ordinal: 0,
    nodeKind: kind,
    nodeRole: 'requirement',
    nodeRoleOverridden: false,
    masterCodeReviewed: false,
    name: `Section ${id}`,
    requirementText: '',
    requiredLevel: kind === 'leaf' ? 'mandatory' : null,
    responseFormat: 'prose',
    sectionType: 'technical',
    sectionTypeOverridden: false,
    status: kind === 'leaf' ? 'pending' : null,
    needsReapproval: false,
    confidence: kind === 'leaf' ? 80 : null,
    targetDate: null,
    source: 'extracted',
    citations: [],
    assignees: [],
    changedByExtraction: false,
    previousText: null,
    requirementCount: kind === 'group' ? 2 : 0,
    responsesCount: 0,
    matched: true,
    version: 1,
    updatedAt: '2026-12-01T10:00:00Z',
    ...over,
  }
}

const ITEMS = [item('1', null, 'group'), item('1.1', '1', 'leaf'), item('1.2', '1', 'leaf'), item('2', null, 'leaf', { nodeRole: 'informational', status: 'acknowledged' })]

describe('requirement tree helpers', () => {
  it('hides the descendants of collapsed groups', () => {
    expect(visibleRows(ITEMS, new Set()).map((i) => i.id)).toEqual(['1', '1.1', '1.2', '2'])
    expect(visibleRows(ITEMS, new Set(['1'])).map((i) => i.id)).toEqual(['1', '2'])
    expect(groupIds(ITEMS)).toEqual(['1'])
  })
  it('only selects leaves and orders assignees owner first', () => {
    expect(selectableLeaves(ITEMS, new Set(['1', '1.2']))).toEqual(['1.2'])
    const u = (n: string) => ({ id: n, displayName: n, email: `${n}@example.com` })
    const withPeople = item('x', null, 'leaf', {
      assignees: [
        { user: u('r'), role: 'reviewer', assignedAt: '' },
        { user: u('o'), role: 'owner', assignedAt: '' },
      ],
    })
    expect(sortedAssignees(withPeople).map((a) => a.role)).toEqual(['owner', 'reviewer'])
  })
  it('knows when extraction is running', () => {
    expect(extractionBusy(undefined)).toBe(false)
    expect(extractionBusy({ status: 'running' } as SectionList['extraction'])).toBe(true)
    expect(extractionBusy({ status: 'ready' } as SectionList['extraction'])).toBe(false)
  })
})

const LIST: SectionList = {
  items: ITEMS,
  stats: {
    sections: 4,
    groups: 1,
    leaves: 3,
    requirements: 2,
    requirementsDrafted: 1,
    requirementsApproved: 0,
    instructions: 0,
    instructionsConfirmed: 0,
    informational: 1,
    draftedPct: 50,
  },
  extraction: {
    status: 'ready',
    aiEnabled: true,
    error: null,
    model: 'mock/claude-opus-5-5',
    provider: 'mock',
    stats: { files: 1, chunks: 1 },
    startedAt: null,
    finishedAt: '2026-12-01T10:00:00Z',
    openFindings: 3,
    snapshot: null,
    canExtract: true,
  },
  canManage: true,
  canAssign: true,
}

const RFP = { id: 'r1', domains: [{ id: 'd', code: 'DES', name: 'DES' }], status: 'extracted', files: [] } as unknown as RfpDetail

function renderTab() {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
    new Response(JSON.stringify(LIST), { status: 200, headers: { 'content-type': 'application/json' } }),
  )
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const root = createRootRoute({ component: () => <RequirementsTab rfp={RFP} /> })
  const router = createRouter({ routeTree: root, history: createMemoryHistory({ initialEntries: ['/'] }) })
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </QueryClientProvider>,
  )
}

describe('RequirementsTab', () => {
  afterEach(() => vi.restoreAllMocks())

  it('shows the section tree, progress and the completeness warning', async () => {
    renderTab()
    const table = await screen.findByRole('table', { name: 'RFP sections' })
    expect(within(table).getAllByTestId('section-row')).toHaveLength(4)
    expect(screen.getByText('4 sections · 2 requirements · click any row to open it')).toBeInTheDocument()
    expect(screen.getByText('Drafted 50%')).toBeInTheDocument()
    expect(screen.getByText(/3 sentence\(s\) with shall \/ must \/ required may be missing/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Re-extract' })).toBeEnabled()
    expect(within(table).getByText('Acknowledged')).toBeInTheDocument()

    // Collapsing the group hides its two children.
    await userEvent.click(screen.getByRole('button', { name: 'Collapse Section 1' }))
    expect(within(table).getAllByTestId('section-row')).toHaveLength(2)

    // Selecting a leaf shows the bulk assign bar; groups have no checkbox.
    expect(screen.queryByLabelText('Select 1 Section 1')).not.toBeInTheDocument()
    await userEvent.click(screen.getByLabelText('Select 2 Section 2'))
    expect(screen.getByRole('region', { name: 'Bulk actions' })).toHaveTextContent('1 selected')
  })

  it('renders only the rows in view for very large trees', async () => {
    const many = Array.from({ length: 600 }, (_, i) => item(`L${i}`, null, 'leaf'))
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
      new Response(JSON.stringify({ ...LIST, items: many }), { status: 200, headers: { 'content-type': 'application/json' } }),
    )
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const root = createRootRoute({ component: () => <RequirementsTab rfp={RFP} /> })
    const router = createRouter({ routeTree: root, history: createMemoryHistory({ initialEntries: ['/'] }) })
    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <RouterProvider router={router} />
        </ToastProvider>
      </QueryClientProvider>,
    )
    const table = await screen.findByRole('table', { name: 'RFP sections' })
    expect(table).toHaveAttribute('aria-rowcount', '601')
    const rendered = within(table).getAllByTestId('section-row').length
    expect(rendered).toBeGreaterThan(10)
    expect(rendered).toBeLessThan(100)
  })

  it('passes filters to the API', async () => {
    renderTab()
    await screen.findByRole('table', { name: 'RFP sections' })
    await userEvent.click(screen.getByRole('button', { name: 'My open' }))
    const urls = vi.mocked(fetch).mock.calls.map((c) => String(c[0]))
    expect(urls.some((u) => u.startsWith('/api/v1/rfps/r1/sections') && u.includes('preset=my_open'))).toBe(true)
  })
})
