import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { apiFetch } from '@/api/client'
import type { ProposalType } from '@/api/types'
import { ProposalTypePicker } from '@/components/rfp/ProposalTypePicker'
import { ProposalTypeBadges } from '@/components/rfp/RfpBadges'

const T = (code: string, name: string, domainCode: string): ProposalType => ({
  id: code,
  code,
  name,
  domainCode,
  description: null,
  aiContext: null,
  sortOrder: 0,
  isActive: true,
})
const TYPES = [T('DES-BLENDING', 'DES - Blending', 'DES'), T('DES-TMS', 'DES - TMS', 'DES'), T('RSBM', 'RSBM', 'RSBM')]

function Harness({ onChange }: { onChange: (v: string[]) => void }) {
  const [value, setValue] = useState<string[]>([])
  return (
    <ProposalTypePicker
      types={TYPES}
      value={value}
      onChange={(v) => {
        setValue(v)
        onChange(v)
      }}
    />
  )
}

describe('proposal types', () => {
  it('groups types by domain and allows several, flagging a joint RFP', async () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)
    expect(screen.getByText('DES', { selector: 'p' })).toBeInTheDocument()
    expect(screen.getByText('RSBM', { selector: 'p' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('checkbox', { name: 'DES - TMS' }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'DES - Blending' }))
    expect(onChange).toHaveBeenLastCalledWith(['DES-TMS', 'DES-BLENDING'])
    expect(screen.queryByText(/Joint RFP/)).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('checkbox', { name: 'RSBM' }))
    expect(screen.getByText(/Joint RFP: visible to the team in each selected domain/)).toBeInTheDocument()

    await userEvent.click(screen.getByRole('checkbox', { name: 'DES - TMS' }))
    expect(onChange).toHaveBeenLastCalledWith(['DES-BLENDING', 'RSBM'])
  })

  it('shows types of other domains as kept, and errors', () => {
    render(
      <ProposalTypePicker
        types={TYPES.slice(0, 2)}
        value={['DES-TMS']}
        onChange={() => {}}
        locked={[{ code: 'RSBM', name: 'RSBM', domainCode: 'RSBM' }]}
        error="Select at least one proposal type."
      />,
    )
    expect(screen.getByText('Other domains')).toBeInTheDocument()
    expect(screen.getByText('(kept)')).toBeInTheDocument()
    expect(screen.getByText('Select at least one proposal type.')).toBeInTheDocument()
  })

  it('renders type badges, falling back to the domain when no type is set', () => {
    const { rerender } = render(<ProposalTypeBadges types={[{ code: 'DES-TMS', name: 'DES - TMS' }]} domainCode="DES" />)
    expect(screen.getByText('DES - TMS')).toBeInTheDocument()
    rerender(<ProposalTypeBadges types={[]} domainCode="DES" showMissing />)
    expect(screen.getByText('DES')).toBeInTheDocument()
    expect(screen.getByText('Type not set')).toBeInTheDocument()
  })

  it('sends array query values as repeated parameters', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('[]', { headers: { 'content-type': 'application/json' } }))
    await apiFetch('/rfps/assignable-users', { query: { domain: ['DES', 'RSBM'] } })
    expect(spy.mock.calls[0]![0]).toBe('/api/v1/rfps/assignable-users?domain=DES&domain=RSBM')
  })
})
