import { Link } from '@tanstack/react-router'
import { Send } from 'lucide-react'
import { useState } from 'react'

import type { SectionDetail } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Input, Select } from '@/components/ui/Field'
import { Spinner } from '@/components/ui/Spinner'
import { ErrorState, errorMessage } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime } from '@/lib/cn'
import { useAssignableUsers, useRfp } from '@/pages/rfps/rfps.api'
import { useRequestReview, useReviewHistory } from './collab.api'

const ACTION_LABEL: Record<string, string> = {
  submit: 'Submitted for review',
  approve: 'Approved',
  request_changes: 'Changes requested',
  reopen: 'Reopened',
  override: 'Override',
}

/** Ask a colleague to review this section: they become a reviewer and get a notification (in-app + e-mail). */
export function RequestReviewCard({ rfpId, d }: { rfpId: string; d: SectionDetail }) {
  const toast = useToast()
  const { me } = useAuth()
  const rfp = useRfp(rfpId)
  const s = d.section
  const mine = s.assignees.some((a) => a.user.id === me?.id && (a.role === 'owner' || a.role === 'contributor'))
  const allowed = s.nodeKind === 'leaf' && (d.capabilities.canAssign || mine)
  const users = useAssignableUsers(allowed && rfp.data ? rfp.data.domains.map((x) => x.code) : [])
  const req = useRequestReview(s.id)
  const [userId, setUserId] = useState('')
  const [message, setMessage] = useState('')
  if (!allowed) return null
  return (
    <Card>
      <CardHeader title="Request a review" description="The person becomes a reviewer of this section and is notified." />
      <CardBody className="space-y-2">
        <Select aria-label="Reviewer to ask" value={userId} onChange={(e) => setUserId(e.target.value)}>
          <option value="">Choose a reviewer…</option>
          {(users.data ?? []).filter((u) => u.id !== me?.id).map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
        </Select>
        <Input aria-label="Message to the reviewer" placeholder="Message (optional)" value={message} onChange={(e) => setMessage(e.target.value)} maxLength={500} />
        <Button size="sm" icon={<Send className="h-4 w-4" />} disabled={!userId} loading={req.isPending}
          onClick={() => req.mutate({ userId, message: message || null }, {
            onSuccess: () => { toast.success('Review requested.'); setUserId(''); setMessage('') },
            onError: (e) => toast.error(errorMessage(e)),
          })}>
          Request review
        </Button>
      </CardBody>
    </Card>
  )
}

/** Approval history of an RFP: every submit, approval and change request, newest first. */
export function ReviewHistoryCard({ rfpId }: { rfpId: string }) {
  const hist = useReviewHistory(rfpId)
  return (
    <Card>
      <CardHeader title="Approval history" description="Every submission, approval and change request on this RFP." />
      <CardBody>
        {hist.isPending ? <Spinner className="text-brand" /> : hist.isError ? <ErrorState error={hist.error} /> : hist.data.length === 0 ? (
          <p className="text-sm text-muted">No reviews yet.</p>
        ) : (
          <ul className="max-h-96 space-y-2 overflow-auto" aria-label="Approval history">
            {hist.data.map((h) => (
              <li key={h.id} className="flex items-start gap-3 text-sm">
                <Badge tone={h.action === 'approve' ? 'success' : h.action === 'request_changes' ? 'warning' : 'info'}>{ACTION_LABEL[h.action] ?? h.action}</Badge>
                <div className="min-w-0">
                  <Link to="/rfps/$rfpId/sections/$sectionId" params={{ rfpId, sectionId: h.sectionId }} className="font-medium text-primary hover:underline">
                    {h.sectionPath} {h.sectionName}
                  </Link>
                  {h.comment && <div className="text-xs">{h.comment}</div>}
                  <div className="text-xs text-muted">{h.actor?.displayName ?? 'Unknown'} · {formatDateTime(h.createdAt)}</div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  )
}
