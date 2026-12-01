import { useState, type FormEvent } from 'react'

import { ApiError } from '@/api/client'
import type { Domain, Role, User } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { InlineError } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { useCreateUser, useUpdateUser } from './users.api'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  roles: Role[]
  domains: Domain[]
  /** When set, the modal edits this user; otherwise it creates a new one. */
  user?: User | null
  isSelf?: boolean
}

export function UserFormModal({ open, onOpenChange, roles, domains, user, isSelf }: Props) {
  const toast = useToast()
  const create = useCreateUser()
  const update = useUpdateUser()
  const editing = !!user

  const [email, setEmail] = useState(user?.email ?? '')
  const [displayName, setDisplayName] = useState(user?.displayName ?? '')
  const [role, setRole] = useState(user?.role ?? 'team_member')
  const [domainCodes, setDomainCodes] = useState<string[]>(user?.domains.map((d) => d.code) ?? [])
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)

  const busy = create.isPending || update.isPending

  function toggleDomain(code: string) {
    setDomainCodes((xs) => (xs.includes(code) ? xs.filter((x) => x !== code) : [...xs, code]))
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setFieldErrors({})
    setFormError(null)
    try {
      if (editing && user) {
        const patch: Record<string, unknown> = {}
        if (displayName.trim() !== user.displayName) patch.displayName = displayName.trim()
        if (role !== user.role) patch.role = role
        const before = user.domains.map((d) => d.code).sort().join(',')
        const domainsChanged = before !== [...domainCodes].sort().join(',')
        await update.mutateAsync({ user, patch, domainCodes: domainsChanged ? domainCodes : undefined })
        toast.success(`${displayName.trim()} updated.`)
      } else {
        await create.mutateAsync({ email: email.trim(), displayName: displayName.trim(), role, domainCodes })
        toast.success(`${displayName.trim()} added.`)
      }
      onOpenChange(false)
    } catch (err) {
      if (err instanceof ApiError) {
        setFieldErrors(err.fieldErrors())
        setFormError(err.status === 412 ? 'This user was changed by someone else. Close and reopen to see the latest version.' : err.message)
      } else {
        setFormError('Could not save the user.')
      }
    }
  }

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? 'Edit user' : 'Add user'}
      description={editing ? undefined : 'Users sign in with Yokogawa single sign-on. Only listed, active users can access the platform.'}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" form="user-form" loading={busy}>
            {editing ? 'Save changes' : 'Add user'}
          </Button>
        </>
      }
    >
      <form id="user-form" onSubmit={onSubmit} className="space-y-4" noValidate>
        <InlineError message={formError} />
        <Field label="Full name" required error={fieldErrors.displayName}>
          {(id, d) => <Input id={id} aria-describedby={d} value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={200} required />}
        </Field>
        <Field label="Email" required error={fieldErrors.email} hint={editing ? 'Email cannot be changed.' : undefined}>
          {(id, d) => (
            <Input id={id} aria-describedby={d} type="email" value={email} onChange={(e) => setEmail(e.target.value)} disabled={editing} required />
          )}
        </Field>
        <Field label="App role" required error={fieldErrors.role} hint={isSelf ? 'You cannot change your own role.' : undefined}>
          {(id, d) => (
            <Select id={id} aria-describedby={d} value={role} onChange={(e) => setRole(e.target.value)} disabled={isSelf}>
              {roles.map((r) => (
                <option key={r.key} value={r.key}>
                  {r.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <fieldset className="space-y-2">
          <legend className="text-xs font-semibold tracking-wide text-slate-600 uppercase">Business domains</legend>
          <p className="text-xs text-muted">Users only see RFPs and library content in the domains selected here.</p>
          <div className="flex flex-wrap gap-3">
            {domains.map((dm) => (
              <label key={dm.id} className="inline-flex items-center gap-2 rounded-md border border-border px-3 py-2 text-sm">
                <input type="checkbox" checked={domainCodes.includes(dm.code)} onChange={() => toggleDomain(dm.code)} className="h-4 w-4 accent-[var(--color-primary)]" />
                <span className="font-semibold">{dm.code}</span>
                {dm.description && <span className="hidden text-xs text-muted sm:inline">{dm.description}</span>}
              </label>
            ))}
          </div>
        </fieldset>
      </form>
    </Modal>
  )
}
