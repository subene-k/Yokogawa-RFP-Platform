import { Link } from '@tanstack/react-router'
import { FileText, ListChecks, Plus, SlidersHorizontal, Upload, Users } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { useAuth } from '@/auth/AuthProvider'
import { ProposalTypeBadges, RfpStatusBadge } from '@/components/rfp/RfpBadges'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader, PageHeader } from '@/components/ui/Card'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState } from '@/components/ui/States'
import { cn, formatDateTime } from '@/lib/cn'
import { NewRfpModal } from './rfps/NewRfpModal'
import { useHomeActivity, useHomeCounts } from './rfps/rfps.api'

/** Emplay Home: four status tiles, quick actions and recent activity — all from real RFP data. */
export function HomePage() {
  const { me, can } = useAuth()
  const counts = useHomeCounts()
  const activity = useHomeActivity()
  const [creating, setCreating] = useState(false)
  if (!me) return null
  const c = counts.data

  const tiles: { label: string; value: number | undefined; accent: string; hint: string }[] = [
    { label: 'New', value: c?.new, accent: 'border-l-sky-400', hint: 'Created, not yet processed' },
    { label: 'In Progress', value: c?.inProgress, accent: 'border-l-blue-700', hint: 'Being extracted, drafted or reviewed' },
    { label: 'Ready to Export', value: c?.readyToExport, accent: 'border-l-green-600', hint: 'All responses approved' },
    { label: 'Due this week', value: c?.dueThisWeek, accent: 'border-l-pink-600', hint: 'Deadline within 7 days' },
  ]

  const actions: { label: string; sub: string; icon: ReactNode; to?: string; onClick?: () => void; show: boolean }[] = [
    { label: 'New RFP', sub: 'Upload tender documents', icon: <Upload className="h-5 w-5" />, onClick: () => setCreating(true), show: can('create_rfp') && me.domains.length > 0 },
    { label: 'Manage users', sub: 'Roles, domains & access', icon: <Users className="h-5 w-5" />, to: '/settings/users', show: can('manage_users') },
    { label: 'Tenant settings', sub: 'Branding & features', icon: <SlidersHorizontal className="h-5 w-5" />, to: '/settings/tenant', show: can('manage_settings') },
    { label: 'Eval criteria', sub: 'Pillars & scoring', icon: <ListChecks className="h-5 w-5" />, to: '/settings/eval-instructions', show: can('manage_settings') },
  ]

  return (
    <>
      <PageHeader
        title={`Welcome back, ${me.displayName.split(' ')[0]}`}
        description={c ? `${c.total} active RFP${c.total === 1 ? '' : 's'} visible to you${c.overdue ? ` · ${c.overdue} overdue` : ''}` : undefined}
        actions={can('create_rfp') && me.domains.length > 0 && <Button icon={<Plus className="h-4 w-4" />} onClick={() => setCreating(true)}>New RFP</Button>}
      />

      {counts.isError ? (
        <Card className="mb-6"><ErrorState error={counts.error} onRetry={() => void counts.refetch()} /></Card>
      ) : (
        <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {tiles.map((t) => (
            <Card key={t.label} className={cn('border-l-4 px-5 py-4', t.accent)} title={t.hint}>
              <div className="text-sm text-muted">{t.label}</div>
              <div className="mt-1 text-3xl font-bold text-ink">{t.value ?? <Spinner size="sm" className="text-brand" />}</div>
            </Card>
          ))}
        </div>
      )}

      <div className="mb-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {actions.filter((a) => a.show).map((a) => {
          const body = (
            <>
              <span className="mb-3 inline-flex h-9 w-9 items-center justify-center rounded-md bg-cyan-50 text-primary">{a.icon}</span>
              <span className="block font-semibold text-ink">{a.label}</span>
              <span className="block text-sm text-muted">{a.sub}</span>
            </>
          )
          const cls = 'block rounded-lg border border-border bg-white p-5 text-left shadow-sm transition hover:border-brand hover:shadow'
          return a.to ? (
            <Link key={a.label} to={a.to} className={cls}>{body}</Link>
          ) : (
            <button key={a.label} type="button" onClick={a.onClick} className={cls}>{body}</button>
          )
        })}
      </div>

      <Card>
        <CardHeader title="Recent activity" />
        {activity.isError ? (
          <ErrorState error={activity.error} onRetry={() => void activity.refetch()} />
        ) : activity.isPending ? (
          <div className="p-8 text-center"><Spinner className="text-brand" /></div>
        ) : activity.data.length === 0 ? (
          <EmptyState
            icon={<FileText className="h-10 w-10" aria-hidden />}
            title="No RFP activity yet"
            description={me.domains.length ? 'RFPs you create or are added to will appear here.' : 'You are not assigned to a business domain yet.'}
          />
        ) : (
          <ul className="divide-y divide-border">
            {activity.data.map((r) => (
              <li key={r.id}>
                <Link to="/rfps/$rfpId" params={{ rfpId: r.id }} className="flex items-center justify-between gap-4 px-5 py-3 hover:bg-slate-50">
                  <div className="min-w-0">
                    <div className="truncate font-medium text-ink">{r.title}</div>
                    <div className="text-xs text-muted">{r.customer ?? '—'} · updated {formatDateTime(r.updatedAt)}</div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <ProposalTypeBadges types={r.proposalTypes} domainCode={r.domain.code} />
                    <RfpStatusBadge status={r.status} outcome={r.outcome} />
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {creating && <NewRfpModal open={creating} onOpenChange={setCreating} />}
    </>
  )
}
