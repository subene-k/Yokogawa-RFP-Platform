import { Link } from '@tanstack/react-router'
import { AlertTriangle, Repeat } from 'lucide-react'
import { useState } from 'react'

import type { AssignmentRow } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { Avatar, Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, PageHeader } from '@/components/ui/Card'
import { Field, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState, errorMessage } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { initials } from '@/lib/cn'
import { formatDate } from '@/lib/rfp'
import { useAssignableUsers } from '@/pages/rfps/rfps.api'
import { useAssignments, useReassign, type AssignmentFilters } from './collab.api'

const CHIPS = 4

/** Emplay M13, improved: one row per person and RFP with that person's own progress, review queue and overdue work. */
export function AssignmentsPage() {
  const { me } = useAuth()
  const [f, setF] = useState<AssignmentFilters>({ domain: '', rfpId: '', assignee: '', customer: '', role: '', overdue: false })
  const [moving, setMoving] = useState<AssignmentRow | null>(null)
  const data = useAssignments(f)
  const set = (p: Partial<AssignmentFilters>) => setF({ ...f, ...p })
  return (
    <>
      <PageHeader title="Assignments" description="Who's working on what across your active RFPs. Progress counts only each person's own sections." />
      <Card>
        <CardBody className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <Select aria-label="Filter by domain" className="h-8 w-32" value={f.domain} onChange={(e) => set({ domain: e.target.value })}>
              <option value="">All domains</option>
              {(me?.domains ?? []).map((d) => <option key={d.code} value={d.code}>{d.code}</option>)}
            </Select>
            <Select aria-label="Filter by RFP" className="h-8 w-60" value={f.rfpId} onChange={(e) => set({ rfpId: e.target.value })}>
              <option value="">All RFPs</option>
              {(data.data?.rfps ?? []).map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
            </Select>
            <Select aria-label="Filter by customer" className="h-8 w-48" value={f.customer} onChange={(e) => set({ customer: e.target.value })}>
              <option value="">All customers</option>
              {(data.data?.customers ?? []).map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
            <Select aria-label="Filter by assignee" className="h-8 w-48" value={f.assignee} onChange={(e) => set({ assignee: e.target.value })}>
              <option value="">Everyone</option>
              <option value="me">Me</option>
              {(data.data?.users ?? []).map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
            </Select>
            <Select aria-label="Filter by role" className="h-8 w-36" value={f.role} onChange={(e) => set({ role: e.target.value })}>
              <option value="">All roles</option>
              <option value="owner">Owner</option>
              <option value="contributor">Contributor</option>
              <option value="reviewer">Reviewer</option>
            </Select>
            <label className="flex items-center gap-1.5 text-sm text-muted">
              <input type="checkbox" checked={f.overdue} onChange={(e) => set({ overdue: e.target.checked })} /> Overdue only
            </label>
          </div>
          {data.isPending ? (
            <div className="p-8 text-center"><Spinner className="text-brand" /></div>
          ) : data.isError ? (
            <ErrorState error={data.error} onRetry={() => void data.refetch()} />
          ) : data.data.rows.length === 0 ? (
            <EmptyState title="No assignments" description="Assign sections on an RFP's Requirements tab; they show up here." />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[960px] text-left text-sm" aria-label="Assignments">
                <thead className="border-b border-border text-xs tracking-wide text-slate-600 uppercase">
                  <tr>
                    <th className="px-2 py-2">Person</th>
                    <th className="px-2 py-2">RFP</th>
                    <th className="px-2 py-2">Sections</th>
                    <th className="px-2 py-2">Progress</th>
                    <th className="px-2 py-2">To review</th>
                    <th className="px-2 py-2">Next due</th>
                    <th className="px-2 py-2" />
                  </tr>
                </thead>
                <tbody>
                  {data.data.rows.map((r) => <Row key={`${r.rfpId}-${r.user.id}`} r={r} onReassign={() => setMoving(r)} />)}
                </tbody>
              </table>
            </div>
          )}
        </CardBody>
      </Card>
      {moving && <ReassignModal row={moving} onClose={() => setMoving(null)} />}
    </>
  )
}

function Row({ r, onReassign }: { r: AssignmentRow; onReassign: () => void }) {
  const pct = r.total ? Math.round((r.drafted / r.total) * 100) : 0
  return (
    <tr className="border-b border-border align-top" data-testid="assignment-row">
      <td className="px-2 py-2">
        <div className="flex items-center gap-2">
          <Avatar text={initials(r.user.displayName)} className="h-7 w-7 text-[10px]" />
          <div>
            <div className="font-medium">{r.user.displayName}</div>
            <div className="flex flex-wrap gap-1">{r.roles.map((x) => <Badge key={x} tone={x === 'owner' ? 'brand' : 'neutral'}>{x}</Badge>)}</div>
          </div>
        </div>
      </td>
      <td className="max-w-[240px] px-2 py-2">
        <Link to="/rfps/$rfpId" params={{ rfpId: r.rfpId }} className="font-medium text-primary hover:underline">{r.rfpTitle}</Link>
        <div className="text-xs text-muted">{[r.domainCode, r.customer, r.rfpDue ? `due ${formatDate(r.rfpDue)}` : null].filter(Boolean).join(' · ')}</div>
      </td>
      <td className="max-w-[300px] px-2 py-2">
        <div className="flex flex-wrap gap-1">
          {r.sections.slice(0, CHIPS).map((s) => (
            <Link key={s.id} to="/rfps/$rfpId/sections/$sectionId" params={{ rfpId: r.rfpId, sectionId: s.id }}
              className={`rounded border px-1.5 py-0.5 text-xs hover:bg-slate-50 ${s.overdue ? 'border-red-300 text-red-700' : 'border-border'}`} title={`${s.name} (${s.role}, ${s.status ?? '—'})`}>
              {s.path} {s.name.length > 24 ? `${s.name.slice(0, 24)}…` : s.name}
            </Link>
          ))}
          {r.sections.length > CHIPS && <span className="text-xs text-muted">+{r.sections.length - CHIPS} more</span>}
        </div>
      </td>
      <td className="w-44 px-2 py-2">
        <div className="text-xs">{r.drafted} of {r.total} answered · {r.approved} approved</div>
        <div className="mt-1 h-1.5 rounded bg-slate-100" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={`${r.user.displayName} progress`}>
          <div className="h-1.5 rounded bg-brand" style={{ width: `${pct}%` }} />
        </div>
      </td>
      <td className="px-2 py-2">{r.reviewQueue ? <Badge tone="info">{r.reviewQueue} waiting</Badge> : <span className="text-xs text-muted">—</span>}</td>
      <td className="px-2 py-2 whitespace-nowrap">
        {r.nextDue ? formatDate(r.nextDue) : <span className="text-muted">—</span>}
        {r.overdue > 0 && <div className="flex items-center gap-1 text-xs text-red-700"><AlertTriangle className="h-3 w-3" aria-hidden /> {r.overdue} overdue</div>}
      </td>
      <td className="px-2 py-2 text-right">
        {r.canReassign && <Button size="sm" variant="secondary" icon={<Repeat className="h-4 w-4" />} onClick={onReassign} aria-label={`Reassign work of ${r.user.displayName}`}>Reassign</Button>}
      </td>
    </tr>
  )
}

function ReassignModal({ row, onClose }: { row: AssignmentRow; onClose: () => void }) {
  const toast = useToast()
  const reassign = useReassign()
  const users = useAssignableUsers(row.domainCode ? [row.domainCode] : [])
  const [to, setTo] = useState('')
  const [picked, setPicked] = useState<string[]>(row.sections.map((s) => s.id))
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={`Reassign work of ${row.user.displayName}`} description={row.rfpTitle}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button disabled={!to || !picked.length} loading={reassign.isPending}
          onClick={() => reassign.mutate({ rfpId: row.rfpId, fromUserId: row.user.id, toUserId: to, sectionIds: picked },
            { onSuccess: (r) => { toast.success(`${r.moved} assignment(s) moved.`); onClose() }, onError: (e) => toast.error(errorMessage(e)) })}>
          Reassign
        </Button>
      </>}>
      <div className="space-y-3">
        <Field label="Move to" required>
          {(id) => (
            <Select id={id} value={to} onChange={(e) => setTo(e.target.value)}>
              <option value="">Choose a person…</option>
              {(users.data ?? []).filter((u) => u.id !== row.user.id).map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
            </Select>
          )}
        </Field>
        <fieldset>
          <legend className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">Sections (roles move with them)</legend>
          <ul className="max-h-60 space-y-1 overflow-auto">
            {row.sections.map((s) => (
              <li key={s.id}>
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={picked.includes(s.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, s.id] : picked.filter((x) => x !== s.id))} />
                  <span className="font-mono text-xs">{s.path}</span> {s.name} <Badge>{s.role}</Badge>
                </label>
              </li>
            ))}
          </ul>
        </fieldset>
      </div>
    </Modal>
  )
}
