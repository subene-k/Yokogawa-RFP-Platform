import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ProposalOutline, RfpDetail } from '@/api/types'
import { ToastProvider } from '@/components/ui/Toast'
import { OutlineTab } from '@/pages/outline/OutlineTab'

const RFP = { id: 'r1', members: [], domains: [] } as unknown as RfpDetail

const entry = (key: string, title: string, included: boolean, over: Partial<ProposalOutline['entries'][number]> = {}) => ({
  key, number: included ? key : '', title, level: key.split('.').length, kind: 'conditional', included,
  reason: included ? 'Triggered by D1 in clauses 5.1.' : 'Not triggered: no tender clause asks for it.',
  autoIncluded: included, overridden: false, ownerRoles: ['solution_engineer'], ownerUserId: null, ownerName: null,
  codes: ['D1'], requirementCount: included ? 1 : 0, triggerClauses: included ? ['5.1.'] : [], volume: 'main', variant: null,
  ...over,
})

const OUTLINE: ProposalOutline = {
  rfpId: 'r1', catalogId: 'des-tms', catalogVersion: 1, catalogName: 'DES TMS master proposal TOC',
  rules: { deviationsAllowed: false, assumptionsAllowed: false, separateCommercial: false, buyerStructure: false, confirmed: false,
    hints: [{ rule: 'deviationsAllowed', value: false, clause: '1.2.', sectionId: 's9', quote: 'bids with deviations will be rejected' }] },
  entries: [
    entry('1.4', 'Qualification and Mandatory Criteria', true, { kind: 'core', variant: 'A', reason: 'Core: always included.' }),
    entry('2.4.2', 'Gate, Site Access', true),
    entry('2.4.4', 'Weighbridge Management', false),
  ],
  unmapped: [{ id: 'u1', clause: '7.3.', name: 'Paint the fence', code: 'U1', reason: null }],
  outOfScope: [], unplaced: [], complianceOnly: 0,
  tagging: { leaves: 3, tagged: 2, untagged: 0, unmapped: 1, reviewed: 1 },
  crossRefs: [], roleOwners: {},
  architecture: { assetId: null, sourceItemId: null, sourceName: null, caption: null, replaced: false, reviewed: false,
    reviewedBy: null, flaggedNames: [], checklist: [] },
  canEdit: true, version: 3,
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
}

function renderTab(outline: unknown, status = 200) {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    if (url.endsWith('/outline/exports') && init?.method === 'POST')
      return json({ title: 'Conflict', status: 409, code: 'export_blocked', detail: 'The customer export is blocked: Tender rules not confirmed (1).' }, 409)
    return json(outline, status)
  })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <OutlineTab rfp={RFP} />
      </ToastProvider>
    </QueryClientProvider>,
  )
}

describe('OutlineTab', () => {
  afterEach(() => vi.restoreAllMocks())

  it('shows sections with their reason, the 1.4 mode and the held requirements', async () => {
    renderTab(OUTLINE)
    const table = await screen.findByRole('table', { name: 'Proposal sections' })
    const weigh = within(table).getByTestId('outline-2.4.4')
    expect(within(weigh).getByText('Excluded')).toBeInTheDocument()
    expect(within(weigh).getByText(/Not triggered/)).toBeInTheDocument()
    expect(within(table).getByText('Mode A')).toBeInTheDocument()
    expect(screen.getByText('Paint the fence')).toBeInTheDocument()
    expect(screen.getByText(/bids with deviations will be rejected/)).toBeInTheDocument()
    expect(screen.getByText('Not confirmed')).toBeInTheDocument()
  })

  it('explains a blocked customer export and offers the override with a reason', async () => {
    renderTab(OUTLINE)
    fireEvent.click(await screen.findByRole('button', { name: 'Customer export' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Tender rules not confirmed')
    expect(screen.getByRole('button', { name: 'Export with open issues' })).toBeDisabled()
  })

  it('needs a reason to exclude a section', async () => {
    renderTab(OUTLINE)
    const row = await screen.findByTestId('outline-2.4.2')
    fireEvent.click(within(row).getByRole('button', { name: 'Exclude' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByRole('button', { name: 'Exclude' })).toBeDisabled()
    fireEvent.change(within(dialog).getByLabelText(/Reason/), { target: { value: 'Gate system is by others' } })
    expect(within(dialog).getByRole('button', { name: 'Exclude' })).toBeEnabled()
  })

  it('explains when the RFP has no master proposal structure', async () => {
    renderTab({ title: 'Conflict', status: 409, code: 'no_master_catalog', detail: 'No master TOC.' }, 409)
    expect(await screen.findByText('No master proposal structure for this RFP')).toBeInTheDocument()
  })
})
