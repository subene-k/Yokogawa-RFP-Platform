import * as Tabs from '@radix-ui/react-tabs'
import { Link, useNavigate, useParams, useSearch } from '@tanstack/react-router'
import { Archive, ArrowLeft, Construction, Pencil, RotateCcw, Send, Trash2, UserPlus } from 'lucide-react'
import { useState } from 'react'

import { ApiError } from '@/api/client'
import type { RfpDetail } from '@/api/types'
import { DomainBadge, DueBadge, RfpStatusBadge } from '@/components/rfp/RfpBadges'
import { Avatar, Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { PageLoader } from '@/components/ui/Spinner'
import { EmptyState, ErrorState } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime, initials } from '@/lib/cn'
import { formatDate, OUTCOME_LABEL } from '@/lib/rfp'
import { NotFoundPage } from '@/pages/StatusPages'
import { AssetsTab } from './AssetsTab'
import { EditRfpModal } from './EditRfpModal'
import { useAssignableUsers, useRfp, useRfpAction, useTeam } from './rfps.api'

/** Typed as string: the RFP list route is generated from the navigation config. */
const RFPS_PATH: string = '/rfps'

/** Emplay per-RFP tabs. Tabs whose module is delivered later show their planned phase. */
export const RFP_TABS = [
  { key: 'summary', label: 'Summary' },
  { key: 'requirements', label: 'Requirements', phase: 4 },
  { key: 'assets', label: 'Assets' },
  { key: 'compliance', label: 'Compliance', phase: 6 },
  { key: 'export', label: 'Export', phase: 9 },
  { key: 'chat', label: 'Chat', phase: 8 },
  { key: 'settings', label: 'Settings', phase: 5 },
] as const

export function RfpDetailPage() {
  const { rfpId } = useParams({ strict: false }) as { rfpId: string }
  const search = useSearch({ strict: false }) as { tab?: string }
  const navigate = useNavigate()
  const rfp = useRfp(rfpId)
  const [editing, setEditing] = useState(false)
  const tab = RFP_TABS.some((t) => t.key === search.tab) ? search.tab! : 'summary'

  if (rfp.isPending) return <PageLoader />
  if (rfp.isError) return rfp.error instanceof ApiError && rfp.error.status === 404 ? <NotFoundPage /> : <ErrorState error={rfp.error} onRetry={() => void rfp.refetch()} />
  const r = rfp.data

  return (
    <>
      <RfpHeader rfp={r} onEdit={() => setEditing(true)} />
      <Tabs.Root value={tab} onValueChange={(t) => void navigate({ to: '/rfps/$rfpId', params: { rfpId }, search: { tab: t }, replace: true })}>
        <Tabs.List aria-label="RFP sections" className="mb-6 flex gap-1 overflow-x-auto border-b border-border">
          {RFP_TABS.map((t) => (
            <Tabs.Trigger
              key={t.key}
              value={t.key}
              className="-mb-px border-b-2 border-transparent px-4 py-2.5 text-sm font-medium text-muted hover:text-ink data-[state=active]:border-brand data-[state=active]:text-primary"
            >
              {t.label}
            </Tabs.Trigger>
          ))}
        </Tabs.List>
        <Tabs.Content value="summary">
          <SummaryTab rfp={r} />
        </Tabs.Content>
        <Tabs.Content value="assets">
          <AssetsTab rfp={r} />
        </Tabs.Content>
        {RFP_TABS.filter((t) => 'phase' in t).map((t) => (
          <Tabs.Content key={t.key} value={t.key}>
            <Card>
              <EmptyState
                icon={<Construction className="h-10 w-10" aria-hidden />}
                title={`${t.label} — scheduled for Phase ${'phase' in t ? t.phase : ''}`}
                description="This tab is part of the approved roadmap and will use this RFP's data once delivered."
              />
            </Card>
          </Tabs.Content>
        ))}
      </Tabs.Root>
      {editing && <EditRfpModal rfp={r} open={editing} onOpenChange={setEditing} />}
    </>
  )
}

function RfpHeader({ rfp, onEdit }: { rfp: RfpDetail; onEdit: () => void }) {
  const toast = useToast()
  const action = useRfpAction(rfp.id)
  const [outcomeOpen, setOutcomeOpen] = useState(false)
  const caps = rfp.capabilities
  const run = (a: Parameters<typeof action.mutate>[0], ok: string) =>
    action.mutate(a, { onSuccess: () => toast.success(ok), onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Action failed.') })

  return (
    <Card className="mb-6">
      <CardBody className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex min-w-0 items-start gap-3">
            <Link to={RFPS_PATH} aria-label="Back to RFPs" className="mt-1 rounded-md border border-border p-1.5 text-muted hover:bg-slate-50">
              <ArrowLeft className="h-4 w-4" />
            </Link>
            <div className="min-w-0">
              <h1 className="text-2xl font-bold break-words text-ink">{rfp.title}</h1>
              <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm">
                <span><span className="text-muted">Customer:</span> {rfp.customer ?? '—'}</span>
                <span><span className="text-muted">Vertical:</span> {rfp.vertical ?? '—'}</span>
                <span><span className="text-muted">Reference:</span> {rfp.referenceNumber ?? '—'}</span>
                <span className="flex items-center gap-2"><span className="text-muted">Due:</span> {rfp.dueAt ? formatDateTime(rfp.dueAt) : 'Not set'} {rfp.dueAt && rfp.status !== 'submitted' && <DueBadge dueAt={rfp.dueAt} />}</span>
              </div>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <DomainBadge code={rfp.domain.code} />
            <RfpStatusBadge status={rfp.status} outcome={rfp.outcome} />
            {rfp.archivedAt && <Badge tone="warning">Archived</Badge>}
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
          <div className="text-xs text-muted">
            Owner <span className="font-medium text-ink">{rfp.owner.displayName}</span> · Created {formatDate(rfp.createdAt)}
            {rfp.createdByName ? ` by ${rfp.createdByName}` : ''} · Updated {formatDateTime(rfp.updatedAt)}
          </div>
          <div className="flex flex-wrap gap-2">
            {caps.canEdit && <Button size="sm" variant="secondary" icon={<Pencil className="h-4 w-4" />} onClick={onEdit}>Edit</Button>}
            {caps.canTransition.includes('submitted') && (
              <Button size="sm" icon={<Send className="h-4 w-4" />} loading={action.isPending} onClick={() => run({ kind: 'transition', to: 'submitted' }, 'Marked as submitted to the buyer.')}>
                Mark as submitted
              </Button>
            )}
            {caps.canTransition.includes('in_progress') && (
              <Button size="sm" variant="secondary" onClick={() => run({ kind: 'transition', to: 'in_progress' }, 'RFP reopened.')}>Reopen</Button>
            )}
            {caps.canRecordOutcome && <Button size="sm" variant="secondary" onClick={() => setOutcomeOpen(true)}>Record outcome</Button>}
            {caps.canArchive &&
              (rfp.archivedAt ? (
                <Button size="sm" variant="secondary" icon={<RotateCcw className="h-4 w-4" />} onClick={() => run({ kind: 'restore' }, 'RFP restored.')}>Restore</Button>
              ) : (
                <Button size="sm" variant="ghost" icon={<Archive className="h-4 w-4" />} onClick={() => run({ kind: 'archive' }, 'RFP archived.')}>Archive</Button>
              ))}
          </div>
        </div>
      </CardBody>
      {outcomeOpen && <OutcomeModal rfp={rfp} onClose={() => setOutcomeOpen(false)} />}
    </Card>
  )
}

function OutcomeModal({ rfp, onClose }: { rfp: RfpDetail; onClose: () => void }) {
  const toast = useToast()
  const action = useRfpAction(rfp.id)
  const [outcome, setOutcome] = useState(rfp.outcome ?? 'won')
  const [reason, setReason] = useState(rfp.outcomeReason ?? '')
  return (
    <Modal
      open
      onOpenChange={(o) => !o && onClose()}
      title="Record outcome"
      description="Used for Win-Loss analysis."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            loading={action.isPending}
            onClick={() =>
              action.mutate(
                { kind: 'outcome', outcome, reason },
                { onSuccess: () => { toast.success('Outcome recorded.'); onClose() }, onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Failed.') },
              )
            }
          >
            Save
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Select aria-label="Outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
          {Object.entries(OUTCOME_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Select>
        <textarea aria-label="Reason" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason (optional)" className="block w-full rounded-md border border-border px-3 py-2 text-sm" />
      </div>
    </Modal>
  )
}

function SummaryTab({ rfp }: { rfp: RfpDetail }) {
  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <div className="space-y-6 lg:col-span-2">
        <Card>
          <CardHeader title="Executive summary" />
          <CardBody>
            <EmptyState
              icon={<Construction className="h-8 w-8" aria-hidden />}
              title="AI summary arrives in Phase 3"
              description="The executive summary, solicitation details, key dates, compliance requirements and requirement highlights will be generated from the tender documents, with page references."
            />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="RFP information" />
          <CardBody>
            <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
              {[
                ['Reference number', rfp.referenceNumber],
                ['Customer / issuer', rfp.customer],
                ['Tender type', rfp.tenderType],
                ['Vertical', rfp.vertical],
                ['Business domain', rfp.domain.name === rfp.domain.code ? rfp.domain.code : `${rfp.domain.code} — ${rfp.domain.name}`],
                ['Submission deadline', rfp.dueAt ? formatDateTime(rfp.dueAt) : null],
                ['Submitted', rfp.submittedAt ? formatDateTime(rfp.submittedAt) : null],
                ['Outcome', rfp.outcome ? `${OUTCOME_LABEL[rfp.outcome]}${rfp.outcomeReason ? ` — ${rfp.outcomeReason}` : ''}` : null],
              ].map(([k, v]) => (
                <div key={k}>
                  <dt className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{k}</dt>
                  <dd className={v ? 'text-ink' : 'text-muted italic'}>{v ?? 'Not stated'}</dd>
                </div>
              ))}
            </dl>
            {rfp.brief && (
              <div className="mt-4 border-t border-border pt-4">
                <div className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Brief</div>
                <p className="mt-1 text-sm whitespace-pre-wrap text-ink">{rfp.brief}</p>
              </div>
            )}
          </CardBody>
        </Card>
      </div>
      <TeamCard rfp={rfp} />
    </div>
  )
}

function TeamCard({ rfp }: { rfp: RfpDetail }) {
  const toast = useToast()
  const team = useTeam(rfp.id)
  const canManage = rfp.capabilities.canManageTeam
  const users = useAssignableUsers(canManage ? rfp.domain.code : '')
  const [userId, setUserId] = useState('')
  const [role, setRole] = useState<'contributor' | 'reviewer'>('contributor')
  const onError = (e: unknown) => toast.error(e instanceof ApiError ? e.message : 'The change could not be saved.')
  const memberIds = new Set(rfp.members.map((m) => m.user.id))

  return (
    <Card className="self-start">
      <CardHeader title={`Team (${rfp.members.length})`} description="Section-level assignments arrive with Requirements (Phase 4)." />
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
