import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { ResponseOut } from '@/api/types'
import { AnswerBody } from '@/pages/rfps/SectionDetailPage'

const base: ResponseOut = {
  id: 'r1',
  versionNo: 1,
  body: 'Overfill protection is certified to SIL 2.\n\nWe will confirm details later.',
  origin: 'ai_draft',
  isCurrent: true,
  createdBy: null,
  createdAt: '2026-12-02T10:00:00Z',
  citations: [{ paragraph: 0, label: 'L1', chunkId: 'c1', itemId: 'i1', itemName: 'TMS brochure', pageFrom: 2, snippet: 'SIL 2 certified.' }],
  gaps: ['Delivery time is not covered by the library.'],
  unsupported: [1],
  confidence: 70,
  model: 'mock/claude-opus-5-5',
  refineInstruction: null,
  guidelineVersion: 3,
  droppedCitations: 1,
}

describe('AnswerBody', () => {
  it('shows sources per paragraph and flags unsupported paragraphs and gaps', () => {
    render(<AnswerBody r={base} />)
    expect(screen.getByText('[L1]')).toHaveAttribute('title', 'TMS brochure, p.2')
    expect(screen.getByText('No sources — verify before approving')).toBeInTheDocument()
    expect(screen.getByText('1 paragraph(s) without a source')).toBeInTheDocument()
    expect(screen.getByText('Delivery time is not covered by the library.')).toBeInTheDocument()
    expect(screen.getByText('1 invalid reference(s) removed')).toBeInTheDocument()
    expect(screen.getByText('guidelines v3')).toBeInTheDocument()
    expect(screen.getByText('References (1)')).toBeInTheDocument()
  })

  it('shows a hand-written answer without AI labels or flags', () => {
    render(<AnswerBody r={{ ...base, origin: 'human', citations: [], unsupported: [], gaps: [], confidence: null, droppedCitations: 0, guidelineVersion: null, model: null }} />)
    expect(screen.queryByText(/without a source/)).not.toBeInTheDocument()
    expect(screen.queryByText('AI draft')).not.toBeInTheDocument()
    expect(screen.getByTestId('response-body')).toHaveTextContent('We will confirm details later.')
  })
})
