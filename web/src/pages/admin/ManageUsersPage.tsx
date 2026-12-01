import type { ColumnDef } from '@tanstack/react-table'
import { Pencil, Search, UserPlus } from 'lucide-react'
import { useDeferredValue, useMemo, useState } from 'react'

import { ApiError } from '@/api/client'
import type { User } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { Avatar, Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader, PageHeader } from '@/components/ui/Card'
import { DataTable } from '@/components/ui/DataTable'
import { Input } from '@/components/ui/Field'
import { EmptyState, ErrorState } from '@/components/ui/States'
import { Switch } from '@/components/ui/Switch'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime, initials } from '@/lib/cn'
import { PermissionsMatrix } from './PermissionsMatrix'
import { UserFormModal } from './UserFormModal'
import { useDomains, useRoles, useUpdateUser, useUsers } from './users.api'

const PAGE_SIZE = 10

export function ManageUsersPage() {
  const { me } = useAuth()
  const toast = useToast()
  const [search, setSearch] = useState('')
  const q = useDeferredValue(search.trim())
  const [page, setPage] = useState(1)
  const [modal, setModal] = useState<{ open: boolean; user: User | null }>({ open: false, user: null })

  const users = useUsers(q, page, PAGE_SIZE)
  const roles = useRoles()
  const domains = useDomains()
  const update = useUpdateUser()

  const columns = useMemo<ColumnDef<User, unknown>[]>(
    () => [
      {
        header: 'Name',
        cell: ({ row }) => (
          <div className="flex items-center gap-3">
            <Avatar text={initials(row.original.displayName)} />
            <span className="font-medium text-ink">{row.original.displayName}</span>
          </div>
        ),
      },
      { header: 'Email', cell: ({ row }) => <span className="text-muted">{row.original.email}</span> },
      { header: 'App role', cell: ({ row }) => row.original.roleLabel },
      {
        header: 'Domains',
        cell: ({ row }) =>
          row.original.domains.length ? (
            <span className="flex gap-1">
              {row.original.domains.map((d) => (
                <Badge key={d.id} tone="brand">{d.code}</Badge>
              ))}
            </span>
          ) : (
            <Badge tone="warning">None</Badge>
          ),
      },
      {
        header: 'Status',
        cell: ({ row }) => {
          const u = row.original
          const self = u.id === me?.id
          return (
            <span className="flex items-center gap-2">
              <Switch
                label={`${u.isActive ? 'Deactivate' : 'Activate'} ${u.displayName}`}
                checked={u.isActive}
                disabled={self || update.isPending}
                onCheckedChange={(checked) =>
                  update.mutate(
                    { user: u, patch: { isActive: checked } },
                    {
                      onSuccess: () => toast.success(`${u.displayName} ${checked ? 'activated' : 'deactivated'}.`),
                      onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Update failed.'),
                    },
                  )
                }
              />
              <span className="text-xs text-muted">{u.isActive ? 'Active' : 'Inactive'}</span>
            </span>
          )
        },
      },
      { header: 'Last login', cell: ({ row }) => <span className="text-xs text-muted">{formatDateTime(row.original.lastLoginAt)}</span> },
      {
        header: () => <span className="sr-only">Actions</span>,
        id: 'actions',
        cell: ({ row }) => (
          <Button variant="ghost" size="sm" aria-label={`Edit ${row.original.displayName}`} onClick={() => setModal({ open: true, user: row.original })}>
            <Pencil className="h-4 w-4" />
          </Button>
        ),
      },
    ],
    [me?.id, update, toast],
  )

  return (
    <>
      <PageHeader title="Manage Users" description="Manage user access, roles, business domains and permissions." />

      <Card>
        <CardHeader
          title="Team members"
          actions={
            <>
              <div className="relative">
                <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden />
                <Input
                  aria-label="Search users"
                  placeholder="Search users…"
                  className="h-9 w-64 pl-9"
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value)
                    setPage(1)
                  }}
                />
              </div>
              <Button size="sm" icon={<UserPlus className="h-4 w-4" />} onClick={() => setModal({ open: true, user: null })} disabled={!roles.data || !domains.data}>
                Add user
              </Button>
            </>
          }
        />
        {users.isError ? (
          <ErrorState error={users.error} onRetry={() => void users.refetch()} />
        ) : (
          <DataTable
            caption="Users"
            columns={columns}
            data={users.data?.items ?? []}
            loading={users.isPending}
            page={page}
            pageSize={PAGE_SIZE}
            total={users.data?.total}
            onPageChange={setPage}
            empty={<EmptyState title={q ? 'No users match your search' : 'No users yet'} />}
          />
        )}
      </Card>

      <PermissionsMatrix />

      {modal.open && roles.data && domains.data && (
        <UserFormModal
          key={modal.user?.id ?? 'new'}
          open={modal.open}
          onOpenChange={(open) => setModal((m) => ({ ...m, open }))}
          roles={roles.data}
          domains={domains.data}
          user={modal.user}
          isSelf={modal.user?.id === me?.id}
        />
      )}
    </>
  )
}
