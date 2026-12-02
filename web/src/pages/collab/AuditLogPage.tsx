import { ChevronLeft, ChevronRight, Download } from 'lucide-react'
import { Fragment, useState } from 'react'

import { useAuth } from '@/auth/AuthProvider'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, PageHeader } from '@/components/ui/Card'
import { Input, Select } from '@/components/ui/Field'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState } from '@/components/ui/States'
import { formatDateTime } from '@/lib/cn'
import { auditCsvUrl, useAudit, useAuditActions, type AuditFilters } from './collab.api'

const ENTITY_TYPES = ['rfp', 'section', 'library_item', 'compliance_run', 'compliance_vocabulary', 'user', 'tenant_settings', 'rfp_file']

/** Audit viewer (Admin): who changed what and when, with before / after values. Read-only; the log is append-only. */
export function AuditLogPage() {
  const { me } = useAuth()
  const [f, setF] = useState<AuditFilters>({ action: '', entityType: '', actor: '', domain: '', from: '', to: '', page: 1 })
  const [open, setOpen] = useState<string | null>(null)
  const data = useAudit(f)
  const actions = useAuditActions()
  const set = (p: Partial<AuditFilters>) => setF({ ...f, page: 1, ...p })
  const prefixes = [...new Set((actions.data ?? []).map((a) => `${a.split('.')[0]}.`))]
  const pages = data.data ? Math.max(1, Math.ceil(data.data.total / 50)) : 1
  return (
    <>
      <PageHeader
        title="Audit Log"
        description="Every change in the platform: who, what, when, before and after. Entries cannot be edited or deleted."
        actions={<a href={auditCsvUrl(f)} className="inline-flex h-9 items-center gap-2 rounded-md border border-border bg-white px-3 text-sm shadow-sm hover:bg-slate-50"><Download className="h-4 w-4" /> Export CSV</a>}
      />
      <Card>
        <CardBody className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <Select aria-label="Filter by action" className="h-8 w-64" value={f.action} onChange={(e) => set({ action: e.target.value })}>
              <option value="">All actions</option>
              {prefixes.map((p) => <option key={p} value={p}>{p}* (all)</option>)}
              {(actions.data ?? []).map((a) => <option key={a} value={a}>{a}</option>)}
            </Select>
            <Select aria-label="Filter by entity" className="h-8 w-48" value={f.entityType} onChange={(e) => set({ entityType: e.target.value })}>
              <option value="">All entities</option>
              {ENTITY_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
            </Select>
            <Select aria-label="Filter by domain" className="h-8 w-32" value={f.domain} onChange={(e) => set({ domain: e.target.value })}>
              <option value="">All domains</option>
              {(me?.domains ?? []).map((d) => <option key={d.code} value={d.code}>{d.code}</option>)}
            </Select>
            <label className="flex items-center gap-1 text-sm text-muted">From <Input aria-label="From date" type="date" className="h-8 w-40" value={f.from} onChange={(e) => set({ from: e.target.value })} /></label>
            <label className="flex items-center gap-1 text-sm text-muted">To <Input aria-label="To date" type="date" className="h-8 w-40" value={f.to} onChange={(e) => set({ to: e.target.value })} /></label>
            {f.actor && <Button size="sm" variant="ghost" onClick={() => set({ actor: '' })}>Clear person filter</Button>}
          </div>
          {data.isPending ? (
            <div className="p-8 text-center"><Spinner className="text-brand" /></div>
          ) : data.isError ? (
            <ErrorState error={data.error} onRetry={() => void data.refetch()} />
          ) : data.data.items.length === 0 ? (
            <EmptyState title="No entries" description="No audit entries match these filters." />
          ) : (
            <>
              <table className="w-full text-left text-sm" aria-label="Audit entries">
                <thead className="border-b border-border text-xs tracking-wide text-slate-600 uppercase">
                  <tr><th className="px-2 py-2">When</th><th className="px-2 py-2">Who</th><th className="px-2 py-2">Action</th><th className="px-2 py-2">Entity</th><th className="px-2 py-2">Domain</th><th /></tr>
                </thead>
                <tbody>
                  {data.data.items.map((e) => (
                    <Fragment key={e.id}>
                      <tr className="border-b border-border">
                        <td className="px-2 py-2 whitespace-nowrap">{formatDateTime(e.createdAt)}</td>
                        <td className="px-2 py-2">
                          {e.actorId ? <button type="button" className="text-primary hover:underline" onClick={() => set({ actor: e.actorId ?? '' })}>{e.actorName ?? 'Unknown'}</button> : <span className="text-muted">System</span>}
                        </td>
                        <td className="px-2 py-2 font-mono text-xs">{e.action}</td>
                        <td className="px-2 py-2 text-xs">{e.entityType}{e.entityId ? <span className="text-muted"> · {e.entityId.slice(0, 8)}</span> : null}</td>
                        <td className="px-2 py-2">{e.domainCode ? <Badge>{e.domainCode}</Badge> : null}</td>
                        <td className="px-2 py-2 text-right">
                          {(e.before || e.after) && <Button size="sm" variant="ghost" onClick={() => setOpen(open === e.id ? null : e.id)} aria-expanded={open === e.id}>Details</Button>}
                        </td>
                      </tr>
                      {open === e.id && (
                        <tr className="border-b border-border bg-slate-50">
                          <td colSpan={6} className="px-2 py-2">
                            <div className="grid gap-2 md:grid-cols-2">
                              <div><div className="text-xs font-semibold text-slate-600">Before</div><pre className="overflow-auto text-xs whitespace-pre-wrap">{e.before ? JSON.stringify(e.before, null, 2) : '—'}</pre></div>
                              <div><div className="text-xs font-semibold text-slate-600">After</div><pre className="overflow-auto text-xs whitespace-pre-wrap">{e.after ? JSON.stringify(e.after, null, 2) : '—'}</pre></div>
                            </div>
                            {e.requestId && <div className="mt-1 text-[11px] text-muted">Request {e.requestId}</div>}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
              <div className="flex items-center justify-between text-sm text-muted">
                <span>{data.data.total} entries</span>
                <div className="flex items-center gap-2">
                  <Button size="sm" variant="ghost" icon={<ChevronLeft className="h-4 w-4" />} disabled={f.page <= 1} onClick={() => setF({ ...f, page: f.page - 1 })} aria-label="Previous page" />
                  <span>Page {f.page} of {pages}</span>
                  <Button size="sm" variant="ghost" icon={<ChevronRight className="h-4 w-4" />} disabled={f.page >= pages} onClick={() => setF({ ...f, page: f.page + 1 })} aria-label="Next page" />
                </div>
              </div>
            </>
          )}
        </CardBody>
      </Card>
    </>
  )
}
