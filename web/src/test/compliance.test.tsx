import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { ComplianceOverview } from '@/api/types'
import { StatsRow } from '@/pages/rfps/ComplianceTab'

const stats: ComplianceOverview['stats'] = {
  total: 12, assessed: 10, assessable: 8, score: 68.8, fully: 5, partially: 1, nonCompliant: 1, missing: 1,
  manual: 1, notApplicable: 1, notAssessed: 1, skipped: 1, highRisk: 2, stale: 1, withCode: 6, verified: 4,
  pendingVerification: 2, rejected: 0, missingEvidence: 3, codes: { C: 5, V: 1 },
}

describe('Compliance statistics', () => {
  it('shows the server-computed score and counts', () => {
    render(<StatsRow c={{ stats } as ComplianceOverview} />)
    const region = screen.getByLabelText('Compliance statistics')
    expect(within(region).getByText('68.8%')).toBeInTheDocument()
    expect(within(region).getByText('8 assessable')).toBeInTheDocument()
    expect(within(region).getByText('4 / 6')).toBeInTheDocument()
    expect(within(region).getByText('1 stale assessment(s)')).toBeInTheDocument()
    expect(within(region).getByText('1 / 1')).toBeInTheDocument() // manual / skipped
  })

  it('shows a dash when nothing is assessable yet', () => {
    render(<StatsRow c={{ stats: { ...stats, score: null, assessable: 0 } } as ComplianceOverview} />)
    expect(screen.getByText('—')).toBeInTheDocument()
  })
})
