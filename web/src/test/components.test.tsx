import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Field, Input } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { ErrorState } from '@/components/ui/States'
import { Switch } from '@/components/ui/Switch'
import { initials } from '@/lib/cn'

describe('design system', () => {
  it('Button shows loading state and is disabled', async () => {
    const onClick = vi.fn()
    render(<Button loading onClick={onClick}>Save</Button>)
    const btn = screen.getByRole('button', { name: /save/i })
    expect(btn).toBeDisabled()
    expect(btn).toHaveAttribute('aria-busy', 'true')
    await userEvent.click(btn)
    expect(onClick).not.toHaveBeenCalled()
  })

  it('Field links label, input and error for assistive technology', () => {
    render(<Field label="Email" error="Required">{(id, d) => <Input id={id} aria-describedby={d} invalid />}</Field>)
    const input = screen.getByLabelText('Email')
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(input).toHaveAccessibleDescription('Required')
  })

  it('Modal is labelled and closes with Escape', async () => {
    function Harness() {
      const [open, setOpen] = useState(true)
      return <Modal open={open} onOpenChange={setOpen} title="Add user"><p>body</p></Modal>
    }
    render(<Harness />)
    expect(screen.getByRole('dialog', { name: 'Add user' })).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('Switch toggles and exposes its label', async () => {
    const onChange = vi.fn()
    render(<Switch label="Invite-only access" checked={false} onCheckedChange={onChange} />)
    await userEvent.click(screen.getByRole('switch', { name: 'Invite-only access' }))
    expect(onChange).toHaveBeenCalledWith(true)
  })

  it('ErrorState shows the API message and request reference', () => {
    const err = new ApiError({ title: 'x', status: 403, detail: 'Not allowed', code: 'forbidden', requestId: 'req-42' })
    render(<ErrorState error={err} />)
    expect(screen.getByRole('alert')).toHaveTextContent('Not allowed')
    expect(screen.getByText(/req-42/)).toBeInTheDocument()
  })

  it('Badge renders text and initials helper works', () => {
    render(<Badge tone="brand">DES</Badge>)
    expect(screen.getByText('DES')).toBeInTheDocument()
    expect(initials('Ada Lovelace')).toBe('AL')
    expect(initials('  ')).toBe('?')
  })
})

describe('cn', () => {
  it('lets a later width override the base full width', async () => {
    const { cn } = await import('@/lib/cn')
    expect(cn('block w-full h-10', 'w-40')).toBe('block h-10 w-40')
  })
})
