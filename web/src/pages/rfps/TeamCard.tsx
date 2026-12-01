import { Trash2, UserPlus } from 'lucide-react'
import { useState } from 'react'

import { ApiError } from '@/api/client'
import type { RfpDetail } from '@/api/types'
import { Avatar, Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Select } from '@/components/ui/Field'
import { useToast } from '@/components/ui/Toast'
import { initials } from '@/lib/cn'
import { useAssignableUsers, useTeam } from './rfps.api'

/** RFP team: owner, contributors and reviewers (from any of the RFP's business domains). */
export function TeamCard({ rfp }: { rfp: RfpDetail }) {
  const toast = useToast()
  const team = useTeam(rfp.id)
  const canManage = rfp.capabilities.canManageTeam
  const users = useAssignableUsers(canManage ? rfp.domains.map((d) => d.code) : [])
  const [userId, setUserId] = useState('')
  const [role, setRole] = useState<'contributor' | 'reviewer'>('contributor')
  const onError = (e: unknown) => toast.error(e instanceof ApiError ? e.message : 'The change could not be saved.')
  const memberIds = new Set(rfp.members.map((m) => m.user.id))

  return (
    <Card className="self-start">
      <CardHeader title={`Team (${rfp.members.length})`} description="Section owners, contributors and reviewers are set on the Requirements tab." />
      <CardBody className="space-y-3">
        <ul className="space-y-2">
          {rfp.members.map((m) => (
            <li key={m.user.id} className="flex items-center gap-3">
              <Avatar text={initials(m.user.displayName)} />
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium text-ink">{m.user.displayName}</div>
                <div className="truncate text-xs text-muted">{m.user.email}</div>
              </div>
              <Badge tone={m.role === 'owner' ? 'brand' : 'neutral'}>{m.role}</Badge>
              {canManage && m.role !== 'owner' && (
                <Button variant="ghost" size="sm" aria-label={`Remove ${m.user.displayName}`} onClick={() => team.remove.mutate(m.user.id, { onError })}>
                  <Trash2 className="h-4 w-4" />
                </Button>
              )}
            </li>
          ))}
        </ul>
        {canManage && (
          <div className="space-y-2 border-t border-border pt-3">
            <Select aria-label="User to add" className="h-9" value={userId} onChange={(e) => setUserId(e.target.value)}>
              <option value="">Add a team member…</option>
              {(users.data ?? []).filter((u) => !memberIds.has(u.id)).map((u) => (
                <option key={u.id} value={u.id}>{u.displayName}</option>
              ))}
            </Select>
            <div className="flex gap-2">
              <Select aria-label="Team role" className="h-9" value={role} onChange={(e) => setRole(e.target.value as 'contributor' | 'reviewer')}>
                <option value="contributor">Contributor</option>
                <option value="reviewer">Reviewer</option>
              </Select>
              <Button
                size="sm"
                icon={<UserPlus className="h-4 w-4" />}
                disabled={!userId}
                loading={team.add.isPending}
                onClick={() => team.add.mutate({ userId, role }, { onSuccess: () => { setUserId(''); toast.success('Team member added.') }, onError })}
              >
                Add
              </Button>
            </div>
          </div>
        )}
      </CardBody>
    </Card>
  )
}
