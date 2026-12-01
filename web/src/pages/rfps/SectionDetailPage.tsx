import { Link, useNavigate, useParams } from '@tanstack/react-router'
import { AlertTriangle, ArrowLeft, Check, Clock, Copy, History, Info, MessageSquare, Pencil, Send, Trash2, Undo2 } from 'lucide-react'
import { useState } from 'react'

import { ApiError } from '@/api/client'
import type { SectionDetail, SectionItem } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { CitationChips, SourceViewerProvider } from '@/components/rfp/Citations'
import { Avatar, Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { PageLoader, Spinner } from '@/components/ui/Spinner'
import { ErrorState } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime, initials } from '@/lib/cn'
import { NotFoundPage } from '@/pages/StatusPages'
import {
  FORMAT_LABEL,
  LEVEL_LABEL,
  ROLE_LABEL,
  SECTION_TYPES,
  STATUS_LABEL,
  STATUS_TONE,
  typeLabel,
  useActivity,
  useSection,
  useSectionAction,
  useSections,
  type AssigneeRole,
  type SectionAction,
} from './requirements.api'
import { useAssignableUsers, useRfp } from './rfps.api'

/** Emplay section detail: outline, requirement text from the RFP, response versions, review, assignees. */
export function SectionDetailPage() {
  const { rfpId, sectionId } = useParams({ strict: false }) as { rfpId: string; sectionId: string }
  const section = useSection(sectionId)
  if (section.isPending) return <PageLoader />
  if (section.isError)
    return section.error instanceof ApiError && section.error.status === 404 ? <NotFoundPage /> : <ErrorState error={section.error} onRetry={() => void section.refetch()} />
  return (
    <SourceViewerProvider rfpId={rfpId}>
      <SectionView rfpId={rfpId} d={section.data} />
    </SourceViewerProvider>
  )
}

function useRun(rfpId: string, sid: string) {
  const toast = useToast()
  const action = useSectionAction(rfpId, sid)
  const run = (a: SectionAction, ok?: string, after?: () => void) =>
    action.mutate(a, {
      onSuccess: () => {
        if (ok) toast.success(ok)
        after?.()
      },
      onError: (e) => toast.error(e instanceof ApiError ? e.message : 'The change could not be saved.'),
    })
  return { run, pending: action.isPending }
}

function SectionView({ rfpId, d }: { rfpId: string; d: SectionDetail }) {
  const s = d.section
  const caps = d.capabilities
  const navigate = useNavigate()
  const { run } = useRun(rfpId, s.id)
  const [editing, setEditing] = useState(false)
  const [activity, setActivity] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const back = () => void navigate({ to: '/rfps/$rfpId', params: { rfpId }, search: { tab: 'requirements' } })

  return (
    <div className="space-y-4">
      <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1 text-sm text-muted">
        <Link to="/rfps/$rfpId" params={{ rfpId }} search={{ tab: 'requirements' }} className="inline-flex items-center gap-1 hover:text-ink">
          <ArrowLeft className="h-4 w-4" /> {d.rfpTitle}
        </Link>
        <span>/</span>
        <span>Requirements</span>
        {d.ancestors.map((a) => (
          <span key={a.id} className="inline-flex items-center gap-1">
            <span>/</span>
            <Link to="/rfps/$rfpId/sections/$sectionId" params={{ rfpId, sectionId: a.id }} className="hover:text-ink">
              {a.path} {a.name}
            </Link>
          </span>
        ))}
      </nav>

      <Card>
        <CardBody className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded bg-slate-100 px-1.5 font-mono text-xs text-slate-700">{s.path}</span>
              <h1 className="text-xl font-bold text-ink">{s.name}</h1>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {s.status && <Badge tone={STATUS_TONE[s.status] ?? 'neutral'}>{STATUS_LABEL[s.status] ?? s.status}</Badge>}
              <Badge tone="neutral">{s.nodeKind === 'group' ? 'Group' : ROLE_LABEL[s.nodeRole]}</Badge>
              {s.requiredLevel && <Badge tone={s.requiredLevel === 'mandatory' ? 'danger' : 'neutral'}>{LEVEL_LABEL[s.requiredLevel]}</Badge>}
              {s.needsReapproval && <Badge tone="warning">Needs re-approval</Badge>}
              {s.changedByExtraction && <Badge tone="warning">Changed in re-extraction</Badge>}
              {s.source === 'manual' && <Badge tone="neutral">Added manually</Badge>}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" icon={<History className="h-4 w-4" />} onClick={() => setActivity(true)}>Activity</Button>
            {caps.canEditDetails && <Button size="sm" variant="secondary" icon={<Pencil className="h-4 w-4" />} onClick={() => setEditing(true)}>Edit details</Button>}
            {caps.canEditDetails && <Button size="sm" variant="ghost" icon={<Trash2 className="h-4 w-4" />} onClick={() => setConfirmDelete(true)}>Delete</Button>}
          </div>
        </CardBody>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[260px_minmax(0,1fr)_300px]">
        <Outline rfpId={rfpId} currentId={s.id} />
        <div className="space-y-4">
          <RequirementCard s={s} />
          {s.nodeKind === 'leaf' && <ResponseCard rfpId={rfpId} d={d} />}
          <CommentsCard rfpId={rfpId} d={d} />
          {d.reviews.length > 0 && <ReviewHistory d={d} />}
        </div>
        <AssigneesCard rfpId={rfpId} d={d} />
      </div>

      {editing && <EditDetailsModal rfpId={rfpId} s={s} onClose={() => setEditing(false)} />}
      {activity && <ActivityModal sid={s.id} onClose={() => setActivity(false)} />}
      {confirmDelete && (
        <Modal
          open
          onOpenChange={(o) => !o && setConfirmDelete(false)}
          title="Delete this section?"
          description="The section and everything below it are removed from the requirements. A re-extraction does not bring them back. The history is kept."
          footer={
            <>
              <Button variant="secondary" onClick={() => setConfirmDelete(false)}>Cancel</Button>
              <Button variant="danger" onClick={() => run({ kind: 'delete' }, 'Section deleted.', back)}>Delete</Button>
            </>
          }
        >
          <p className="text-sm">{s.path} {s.name}</p>
        </Modal>
      )}
    </div>
  )
}

function Outline({ rfpId, currentId }: { rfpId: string; currentId: string }) {
  const sections = useSections(rfpId)
  return (
    <Card className="self-start lg:sticky lg:top-4">
      <CardHeader title="Outline" />
      <div className="max-h-[70vh] overflow-y-auto px-2 pb-3">
        {sections.isPending ? (
          <div className="p-4 text-center"><Spinner size="sm" className="text-brand" /></div>
        ) : sections.isError ? null : (
          <ul aria-label="Outline">
            {sections.data.items.map((i) => (
              <li key={i.id}>
                <Link
                  to="/rfps/$rfpId/sections/$sectionId"
                  params={{ rfpId, sectionId: i.id }}
                  aria-current={i.id === currentId ? 'page' : undefined}
                  className={`flex items-start gap-1.5 rounded px-2 py-1 text-xs hover:bg-slate-50 ${i.id === currentId ? 'bg-cyan-50 font-semibold text-primary' : 'text-ink'}`}
                  style={{ paddingLeft: `${0.5 + i.depth * 0.75}rem` }}
                >
                  <span className="shrink-0 font-mono text-[10px] text-slate-500">{i.path}</span>
                  <span className="min-w-0 flex-1 truncate">{i.name}</span>
                  {i.status && <span className="shrink-0 text-[10px] text-muted">{STATUS_LABEL[i.status]}</span>}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  )
}

function RequirementCard({ s }: { s: SectionItem }) {
  return (
    <Card>
      <CardHeader title="Requirement (from RFP)" description={<span className="inline-flex items-center gap-1">Source <CitationChips citations={s.citations} /></span>} />
      <CardBody className="space-y-3">
        <p className="text-sm whitespace-pre-wrap text-ink">{s.requirementText || <span className="text-muted">(Heading only — no requirement text.)</span>}</p>
        {s.changedByExtraction && s.previousText != null && (
          <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
            <div className="font-semibold">Wording before the last re-extraction</div>
            <p className="mt-1 whitespace-pre-wrap">{s.previousText}</p>
          </div>
        )}
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-4">
          <div><dt className="text-muted">Format</dt><dd>{FORMAT_LABEL[s.responseFormat]}</dd></div>
          <div><dt className="text-muted">Category</dt><dd>{typeLabel(s.sectionType)}{s.sectionTypeOverridden ? ' (set by hand)' : ''}</dd></div>
          <div><dt className="text-muted">Confidence</dt><dd>{s.confidence != null ? `${s.confidence}%` : '—'}</dd></div>
          <div><dt className="text-muted">Versions</dt><dd>{s.responsesCount}</dd></div>
        </dl>
      </CardBody>
    </Card>
  )
}

function ResponseCard({ rfpId, d }: { rfpId: string; d: SectionDetail }) {
  const s = d.section
  const caps = d.capabilities
  const { me } = useAuth()
  const toast = useToast()
  const { run, pending } = useRun(rfpId, s.id)
  const current = d.responses.find((r) => r.isCurrent) ?? null
  const [shownId, setShownId] = useState<string | null>(null)
  const shown = d.responses.find((r) => r.id === shownId) ?? current
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [changes, setChanges] = useState(false)
  const [comment, setComment] = useState('')

  if (s.nodeRole === 'informational') {
    return (
      <Card>
        <CardHeader title="Response" />
        <CardBody className="flex items-start gap-2 text-sm text-muted">
          <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <div>Informational — acknowledged automatically. No vendor response is needed; it is excluded from the “drafted” count.</div>
        </CardBody>
      </Card>
    )
  }
  if (s.nodeRole === 'instruction') {
    return (
      <Card>
        <CardHeader title="Response" />
        <CardBody className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <span className="text-muted">Instruction for preparing the bid. Confirm when the bid follows it.</span>
          {s.status === 'confirmed' ? <Badge tone="success">Confirmed</Badge> : caps.canConfirm && (
            <Button size="sm" icon={<Check className="h-4 w-4" />} loading={pending} onClick={() => run({ kind: 'confirm' }, 'Instruction confirmed.')}>Confirm</Button>
          )}
        </CardBody>
      </Card>
    )
  }

  const startEdit = () => { setDraft(current?.body ?? ''); setEditing(true) }
  const authorIsMe = !!current && current.createdBy?.id === me?.id

  return (
    <Card>
      <CardHeader
        title="Response"
        actions={
          d.responses.length > 0 && (
            <Select aria-label="Version" className="h-8 w-40" value={shown?.id ?? ''} onChange={(e) => setShownId(e.target.value)}>
              {d.responses.map((r) => <option key={r.id} value={r.id}>{`v.${String(r.versionNo).padStart(2, '0')}${r.isCurrent ? ' (current)' : ''}`}</option>)}
            </Select>
          )
        }
      />
      <CardBody className="space-y-3">
        {s.needsReapproval && (
          <div className="flex items-center gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            <AlertTriangle className="h-4 w-4" aria-hidden /> Needs re-approval: the answer changed after it was approved.
          </div>
        )}
        {s.status === 'changes_requested' && (
          <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">Changes were requested. See the comments, revise the answer and submit again.</div>
        )}
        {editing ? (
          <div className="space-y-2">
            <textarea aria-label="Response text" rows={8} value={draft} onChange={(e) => setDraft(e.target.value)} className="block w-full rounded-md border border-border px-3 py-2 text-sm" />
            <div className="flex gap-2">
              <Button
                size="sm"
                disabled={!draft.trim()}
                loading={pending}
                onClick={() => run({ kind: 'respond', body: draft, baseVersionNo: current?.versionNo ?? null }, 'Saved as a new version.', () => { setEditing(false); setShownId(null) })}
              >
                Save as new version
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setEditing(false)}>Cancel</Button>
            </div>
          </div>
        ) : shown ? (
          <>
            <div className="text-xs text-muted">
              {shown.createdBy?.displayName ?? 'Unknown'} · {formatDateTime(shown.createdAt)}{shown.isCurrent ? '' : ' · earlier version'}
            </div>
            <p className="text-sm whitespace-pre-wrap text-ink" data-testid="response-body">{shown.body}</p>
          </>
        ) : (
          <p className="text-sm text-muted">No answer yet.</p>
        )}
        {!editing && (
          <div className="flex flex-wrap gap-2 border-t border-border pt-3">
            {caps.canRespond && <Button size="sm" variant="secondary" icon={<Pencil className="h-4 w-4" />} onClick={startEdit}>{current ? 'Edit' : 'Write answer'}</Button>}
            {shown && (
              <Button size="sm" variant="ghost" icon={<Copy className="h-4 w-4" />} onClick={() => void navigator.clipboard?.writeText(shown.body).then(() => toast.success('Copied.'))}>Copy</Button>
            )}
            {caps.canRespond && shown && !shown.isCurrent && (
              <Button size="sm" variant="secondary" icon={<Undo2 className="h-4 w-4" />} onClick={() => run({ kind: 'promote', responseId: shown.id }, 'This version is now current.', () => setShownId(null))}>Make current</Button>
            )}
            {caps.canSubmit && <Button size="sm" icon={<Send className="h-4 w-4" />} loading={pending} onClick={() => run({ kind: 'submit' }, 'Submitted for review.')}>Submit for review</Button>}
            {caps.canReview && <Button size="sm" icon={<Check className="h-4 w-4" />} loading={pending} onClick={() => run({ kind: 'approve' }, 'Section approved.')}>Approve section</Button>}
            {caps.canReview && <Button size="sm" variant="secondary" onClick={() => setChanges(true)}>Request changes</Button>}
            {authorIsMe && !caps.canReview && (s.status === 'drafted' || s.status === 'submitted') && (
              <span className="self-center text-xs text-muted">You wrote this answer, so the section owner or another reviewer must approve it.</span>
            )}
          </div>
        )}
      </CardBody>
      {changes && (
        <Modal
          open
          onOpenChange={(o) => !o && setChanges(false)}
          title="Request changes"
          description="Say what needs to change. The comment is shown to the contributors."
          footer={
            <>
              <Button variant="secondary" onClick={() => setChanges(false)}>Cancel</Button>
              <Button disabled={!comment.trim()} loading={pending} onClick={() => run({ kind: 'request_changes', comment }, 'Changes requested.', () => { setChanges(false); setComment('') })}>Send</Button>
            </>
          }
        >
          <textarea aria-label="What needs to change" rows={4} value={comment} onChange={(e) => setComment(e.target.value)} className="block w-full rounded-md border border-border px-3 py-2 text-sm" />
        </Modal>
      )}
    </Card>
  )
}

function CommentsCard({ rfpId, d }: { rfpId: string; d: SectionDetail }) {
  const { run, pending } = useRun(rfpId, d.section.id)
  const [body, setBody] = useState('')
  return (
    <Card>
      <CardHeader title={`Comments (${d.comments.length})`} />
      <CardBody className="space-y-3">
        {d.comments.map((c) => (
          <div key={c.id} className={`rounded-md border border-border p-3 text-sm ${c.resolvedAt ? 'opacity-60' : ''}`}>
            <div className="flex items-center justify-between gap-2 text-xs text-muted">
              <span><span className="font-medium text-ink">{c.author?.displayName ?? 'Unknown'}</span> · {formatDateTime(c.createdAt)}</span>
              {c.resolvedAt ? <span>Resolved by {c.resolvedBy?.displayName}</span> : (
                <Button size="sm" variant="ghost" onClick={() => run({ kind: 'resolve', commentId: c.id })}>Resolve</Button>
              )}
            </div>
            <p className="mt-1 whitespace-pre-wrap text-ink">{c.body}</p>
          </div>
        ))}
        <div className="flex gap-2">
          <textarea aria-label="New comment" rows={2} value={body} onChange={(e) => setBody(e.target.value)} placeholder="Add a comment" className="block w-full rounded-md border border-border px-3 py-2 text-sm" />
          <Button size="sm" icon={<MessageSquare className="h-4 w-4" />} disabled={!body.trim()} loading={pending} onClick={() => run({ kind: 'comment', body }, undefined, () => setBody(''))}>Post</Button>
        </div>
      </CardBody>
    </Card>
  )
}

const REVIEW_LABEL: Record<string, string> = {
  submit: 'Submitted for review',
  approve: 'Approved',
  request_changes: 'Requested changes',
  confirm: 'Confirmed',
  reopen: 'Reopened',
}

function ReviewHistory({ d }: { d: SectionDetail }) {
  return (
    <Card>
      <CardHeader title="Review history" />
      <CardBody>
        <ul className="space-y-2 text-sm">
          {d.reviews.map((r) => (
            <li key={r.id} className="flex items-start gap-2">
              <Clock className="mt-0.5 h-4 w-4 text-slate-400" aria-hidden />
              <div>
                <span className="font-medium">{REVIEW_LABEL[r.action] ?? r.action}</span> by {r.actor?.displayName ?? 'Unknown'} · <span className="text-xs text-muted">{formatDateTime(r.createdAt)}</span>
                {r.comment && <p className="text-xs text-muted">“{r.comment}”</p>}
              </div>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  )
}

function AssigneesCard({ rfpId, d }: { rfpId: string; d: SectionDetail }) {
  const s = d.section
  const canAssign = d.capabilities.canAssign
  const { me } = useAuth()
  const rfp = useRfp(rfpId)
  const users = useAssignableUsers(canAssign && rfp.data ? rfp.data.domains.map((x) => x.code) : [])
  const { run, pending } = useRun(rfpId, s.id)
  const [userId, setUserId] = useState('')
  const [role, setRole] = useState<AssigneeRole>('contributor')
  const [target, setTarget] = useState(s.targetDate ?? '')
  return (
    <Card className="self-start">
      <CardHeader title={`Assignees (${s.assignees.length})`} />
      <CardBody className="space-y-3">
        <ul className="space-y-2">
          {s.assignees.map((a) => (
            <li key={`${a.user.id}-${a.role}`} className="flex items-center gap-2">
              <Avatar text={initials(a.user.displayName)} className="h-7 w-7 text-[10px]" />
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium">{a.user.displayName}</div>
                <div className="truncate text-xs text-muted">{a.user.email}</div>
              </div>
              <Badge tone={a.role === 'owner' ? 'brand' : 'neutral'}>{a.role}</Badge>
              {canAssign && (
                <Button size="sm" variant="ghost" aria-label={`Remove ${a.user.displayName} as ${a.role}`} onClick={() => run({ kind: 'unassign', userId: a.user.id, role: a.role })}>
                  <Trash2 className="h-4 w-4" />
                </Button>
              )}
            </li>
          ))}
          {!s.assignees.length && <li className="text-sm text-muted">Nobody assigned.</li>}
        </ul>
        {canAssign && s.nodeKind === 'leaf' && (
          <>
            <div className="space-y-2 border-t border-border pt-3">
              <Select aria-label="User to assign" value={userId} onChange={(e) => setUserId(e.target.value)}>
                <option value="">Add user…</option>
                {(users.data ?? []).map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
              </Select>
              <div className="flex gap-2">
                <Select aria-label="Assignee role" value={role} onChange={(e) => setRole(e.target.value as AssigneeRole)}>
                  <option value="contributor">Contributor</option>
                  <option value="reviewer">Reviewer</option>
                  <option value="owner">Owner</option>
                </Select>
                <Button size="sm" disabled={!userId} loading={pending} onClick={() => run({ kind: 'assign', userId, role }, 'Assigned.', () => setUserId(''))}>Add</Button>
              </div>
              {me && (
                <div className="text-xs text-muted">
                  Assign me:{' '}
                  {(['owner', 'reviewer', 'contributor'] as const).map((r, i) => (
                    <span key={r}>
                      {i > 0 && ' · '}
                      <button type="button" className="text-primary hover:underline" onClick={() => run({ kind: 'assign', userId: me.id, role: r }, 'Assigned.')}>{typeLabel(r)}</button>
                    </span>
                  ))}
                </div>
              )}
            </div>
            <Field label="Target date">
              {(id) => (
                <div className="flex gap-2">
                  <Input id={id} type="date" value={target} onChange={(e) => setTarget(e.target.value)} />
                  <Button size="sm" variant="secondary" onClick={() => run({ kind: 'target', date: target || null }, 'Target date saved.')}>Save</Button>
                </div>
              )}
            </Field>
          </>
        )}
        {!canAssign && s.targetDate && <p className="text-sm"><span className="text-muted">Target date:</span> {s.targetDate}</p>}
      </CardBody>
    </Card>
  )
}

function EditDetailsModal({ rfpId, s, onClose }: { rfpId: string; s: SectionItem; onClose: () => void }) {
  const { run, pending } = useRun(rfpId, s.id)
  const [name, setName] = useState(s.name)
  const [text, setText] = useState(s.requirementText)
  const [role, setRole] = useState(s.nodeRole)
  const [level, setLevel] = useState(s.requiredLevel ?? 'none')
  const [fmt, setFmt] = useState(s.responseFormat)
  const [type, setType] = useState(s.sectionType)
  return (
    <Modal
      open
      onOpenChange={(o) => !o && onClose()}
      title="Edit details"
      description="Changes to type or category are kept when requirements are re-extracted. Every change is recorded in the activity log."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            disabled={!name.trim()}
            loading={pending}
            onClick={() =>
              run(
                {
                  kind: 'update',
                  version: s.version,
                  body: {
                    name,
                    requirementText: text,
                    nodeRole: role as 'requirement',
                    requiredLevel: level as 'mandatory',
                    responseFormat: fmt as 'prose',
                    sectionType: type as 'other',
                  },
                },
                'Details saved.',
                onClose,
              )
            }
          >
            Save
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="Name" required>{(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Requirement text">
          {(id) => <textarea id={id} rows={5} value={text} onChange={(e) => setText(e.target.value)} className="block w-full rounded-md border border-border px-3 py-2 text-sm" />}
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Type">
            {(id) => <Select id={id} value={role} onChange={(e) => setRole(e.target.value)}>{Object.entries(ROLE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}
          </Field>
          <Field label="Required level">
            {(id) => (
              <Select id={id} value={level} onChange={(e) => setLevel(e.target.value)}>
                <option value="mandatory">Mandatory</option>
                <option value="good_to_have">Good to have</option>
                <option value="none">None</option>
              </Select>
            )}
          </Field>
          <Field label="Format">
            {(id) => <Select id={id} value={fmt} onChange={(e) => setFmt(e.target.value)}>{Object.entries(FORMAT_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}
          </Field>
          <Field label="Category">
            {(id) => <Select id={id} value={type} onChange={(e) => setType(e.target.value)}>{SECTION_TYPES.map((t) => <option key={t} value={t}>{typeLabel(t)}</option>)}</Select>}
          </Field>
        </div>
      </div>
    </Modal>
  )
}

const ACTION_LABEL: Record<string, string> = {
  'section.create': 'Created',
  'section.update': 'Edited details',
  'section.type_override': 'Changed type / category',
  'section.delete': 'Deleted',
  'section.target_date': 'Set target date',
  'section.assign': 'Assigned',
  'section.unassign': 'Unassigned',
  'section.response_saved': 'Saved an answer',
  'section.response_promoted': 'Made an earlier version current',
  'section.submitted': 'Submitted for review',
  'section.approved': 'Approved',
  'section.changes_requested': 'Requested changes',
  'section.confirmed': 'Confirmed',
  'section.comment': 'Commented',
  'section.comment_resolved': 'Resolved a comment',
}

function ActivityModal({ sid, onClose }: { sid: string; onClose: () => void }) {
  const activity = useActivity(sid, true)
  return (
    <Modal open size="lg" onOpenChange={(o) => !o && onClose()} title="Activity" description="Who changed what, newest first." footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      {activity.isPending ? (
        <div className="py-6 text-center"><Spinner className="text-brand" /></div>
      ) : activity.isError ? (
        <ErrorState error={activity.error} />
      ) : activity.data.length === 0 ? (
        <p className="text-sm text-muted">No changes recorded yet.</p>
      ) : (
        <ul className="space-y-2 text-sm" aria-label="Activity">
          {activity.data.map((e) => (
            <li key={e.id} className="border-b border-border pb-2">
              <div><span className="font-medium">{ACTION_LABEL[e.action] ?? e.action}</span> · {e.actor?.displayName ?? 'System'} · <span className="text-xs text-muted">{formatDateTime(e.createdAt)}</span></div>
              {(e.before || e.after) && (
                <div className="mt-0.5 font-mono text-[11px] text-muted">
                  {e.before ? `${JSON.stringify(e.before)} → ` : ''}{e.after ? JSON.stringify(e.after) : ''}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Modal>
  )
}
