import { Lock } from 'lucide-react'

import { ApiError } from '@/api/client'
import { Badge } from '@/components/ui/Badge'
import { Card, CardHeader } from '@/components/ui/Card'
import { Spinner } from '@/components/ui/Spinner'
import { ErrorState } from '@/components/ui/States'
import { Switch } from '@/components/ui/Switch'
import { useToast } from '@/components/ui/Toast'
import { usePermissions, useSetPermission } from './users.api'

/** Role x permission matrix (Emplay: "Default permissions auto-mapped by role. Override as needed."). */
export function PermissionsMatrix() {
  const matrix = usePermissions()
  const setPermission = useSetPermission()
  const toast = useToast()

  return (
    <Card className="mt-6">
      <CardHeader
        title="Permissions matrix"
        description="Default permissions are mapped by role. Changes apply immediately and are recorded in the audit log. Section-level roles (Owner, Contributor, Reviewer) are assigned per RFP."
      />
      {matrix.isError ? (
        <ErrorState error={matrix.error} onRetry={() => void matrix.refetch()} />
      ) : !matrix.data ? (
        <div className="p-8 text-center">
          <Spinner className="text-brand" />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Permissions by role</caption>
            <thead className="border-b border-border bg-slate-50">
              <tr>
                <th scope="col" className="px-4 py-2.5 text-left text-[11px] font-semibold tracking-wider text-slate-500 uppercase">
                  Permission
                </th>
                {matrix.data.roles.map((r) => (
                  <th key={r.key} scope="col" className="px-4 py-2.5 text-center text-[11px] font-semibold tracking-wider text-slate-500 uppercase">
                    {r.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {matrix.data.permissions.map((p) => (
                <tr key={p.key}>
                  <th scope="row" className="px-4 py-3 text-left font-medium text-ink">
                    <span className="flex items-center gap-2">
                      {p.label}
                      {p.yokogawa && <Badge tone="info">Yokogawa</Badge>}
                    </span>
                    {p.description && <span className="block text-xs font-normal text-muted">{p.description}</span>}
                  </th>
                  {matrix.data.roles.map((r) => {
                    const locked = p.lockedRoles.includes(r.key)
                    return (
                      <td key={r.key} className="px-4 py-3 text-center">
                        <span className="inline-flex items-center gap-1">
                          <Switch
                            label={`${p.label} for ${r.label}`}
                            checked={!!p.roles[r.key]}
                            disabled={locked || setPermission.isPending}
                            onCheckedChange={(enabled) =>
                              setPermission.mutate(
                                { role: r.key, permission: p.key, enabled },
                                { onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Could not update permission.') },
                              )
                            }
                          />
                          {locked && <Lock className="h-3.5 w-3.5 text-slate-400" aria-label="Locked to prevent lock-out" />}
                        </span>
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}
