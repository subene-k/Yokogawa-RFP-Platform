import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '@/api/client'
import { Badge } from '@/components/ui/Badge'
import { Card, CardBody, CardHeader, PageHeader } from '@/components/ui/Card'
import { Select } from '@/components/ui/Field'
import { Spinner } from '@/components/ui/Spinner'
import { ErrorState } from '@/components/ui/States'

interface UsageRow {
  key: string
  calls: number
  failed: number
  inputTokens: number
  outputTokens: number
  cacheReadTokens: number
  costUsd: number
  avgLatencyMs: number
}

interface Usage {
  days: number
  totals: UsageRow
  localShare: number | null
  byProvider: UsageRow[]
  bySkill: UsageRow[]
  byModel: UsageRow[]
  byDay: UsageRow[]
  todayCostUsd: number
  dailyBudgetUsd: number
  recentErrors: { at: string; skill: string; provider: string | null; error: string | null }[]
}

const PROVIDER_LABEL: Record<string, string> = {
  local: 'Local model (on this server)',
  anthropic: 'Claude (cloud, billed)',
  cache: 'Answered from cache',
  mock: 'Test double (mock)',
  none: 'Not answered',
}

const n = (v: number) => v.toLocaleString()
const usd = (v: number) => `$${v.toFixed(v < 1 ? 4 : 2)}`

/** Settings → AI Usage: token utilisation, local vs cloud, cost and budget (D-090). */
export function AiUsagePage() {
  const [days, setDays] = useState(30)
  const q = useQuery({
    queryKey: ['ai-usage', days],
    queryFn: ({ signal }) => apiFetch<Usage>(`/ai/usage?days=${days}`, { signal }),
    refetchInterval: 30_000,
  })
  return (
    <>
      <PageHeader
        title="AI Usage"
        description="Tokens used per task and model. Light and standard tasks run on the local model (no cost); heavy tasks use Claude, or the local model when Claude is unavailable. Repeated identical requests are answered from the cache."
        actions={
          <Select aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))} className="w-40">
            {[1, 7, 30, 90].map((d) => <option key={d} value={d}>{d === 1 ? 'Last 24 hours' : `Last ${d} days`}</option>)}
          </Select>
        }
      />
      {q.isPending ? <Spinner className="text-brand" /> : q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : <UsageView u={q.data} />}
    </>
  )
}

function UsageView({ u }: { u: Usage }) {
  const budgetPct = u.dailyBudgetUsd > 0 ? Math.min(100, (u.todayCostUsd / u.dailyBudgetUsd) * 100) : 0
  const maxDay = Math.max(1, ...u.byDay.map((d) => d.inputTokens + d.outputTokens))
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Usage totals">
        <Stat label="AI requests" value={n(u.totals.calls)} hint={`${n(u.totals.failed)} failed`} />
        <Stat label="Tokens (in / out)" value={`${n(u.totals.inputTokens)} / ${n(u.totals.outputTokens)}`} hint={`${n(u.totals.cacheReadTokens)} read from Claude's prompt cache`} />
        <Stat label="Handled locally or from cache" value={u.localShare === null ? '—' : `${Math.round(u.localShare * 100)}%`} hint="of answered requests" />
        <Stat label="Cloud cost today" value={usd(u.todayCostUsd)} hint={u.dailyBudgetUsd > 0 ? `of ${usd(u.dailyBudgetUsd)} daily budget` : 'no daily budget'}>
          {u.dailyBudgetUsd > 0 && (
            <div className="mt-2 h-2 rounded bg-slate-100" role="meter" aria-label="Daily budget used" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(budgetPct)}>
              <div className={`h-2 rounded ${budgetPct > 90 ? 'bg-red-600' : 'bg-brand'}`} style={{ width: `${budgetPct}%` }} />
            </div>
          )}
        </Stat>
      </div>
      <Card>
        <CardHeader title="Tokens per day" />
        <CardBody>
          {u.byDay.length === 0 ? <p className="text-sm text-muted">No AI requests in this period.</p> : (
            <ul className="space-y-1 text-xs" aria-label="Tokens per day">
              {u.byDay.map((d) => (
                <li key={d.key} className="grid grid-cols-[6rem_1fr_9rem] items-center gap-2">
                  <span className="text-muted">{d.key}</span>
                  <span className="h-3 rounded bg-brand/80" style={{ width: `${Math.max(1, ((d.inputTokens + d.outputTokens) / maxDay) * 100)}%` }} />
                  <span className="text-right">{n(d.inputTokens + d.outputTokens)} · {usd(d.costUsd)}</span>
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>
      <div className="grid gap-6 xl:grid-cols-2">
        <UsageTable title="By provider" rows={u.byProvider} label={(k) => PROVIDER_LABEL[k] ?? k} />
        <UsageTable title="By model" rows={u.byModel} />
      </div>
      <UsageTable title="By task (skill)" rows={u.bySkill} />
      {u.recentErrors.length > 0 && (
        <Card>
          <CardHeader title="Recent failures" />
          <CardBody>
            <ul className="space-y-1 text-sm" aria-label="Recent AI failures">
              {u.recentErrors.map((e, i) => (
                <li key={i} className="flex flex-wrap gap-2"><span className="text-muted">{new Date(e.at).toLocaleString()}</span> <Badge>{e.skill}</Badge> <span>{e.provider ?? '—'}</span> <span className="text-red-800">{e.error}</span></li>
              ))}
            </ul>
          </CardBody>
        </Card>
      )}
    </div>
  )
}

function Stat({ label, value, hint, children }: { label: string; value: string; hint?: string; children?: React.ReactNode }) {
  return (
    <Card>
      <CardBody>
        <div className="text-xs font-semibold tracking-wide text-muted uppercase">{label}</div>
        <div className="mt-1 text-2xl font-bold text-ink">{value}</div>
        {hint && <div className="text-xs text-muted">{hint}</div>}
        {children}
      </CardBody>
    </Card>
  )
}

function UsageTable({ title, rows, label }: { title: string; rows: UsageRow[]; label?: (k: string) => string }) {
  return (
    <Card>
      <CardHeader title={title} />
      <CardBody className="overflow-x-auto">
        <table className="w-full text-sm" aria-label={title}>
          <thead className="text-left text-xs text-muted uppercase">
            <tr><th className="py-1 pr-2">Name</th><th className="pr-2 text-right">Requests</th><th className="pr-2 text-right">Failed</th><th className="pr-2 text-right">Tokens in</th><th className="pr-2 text-right">Tokens out</th><th className="pr-2 text-right">Cost</th><th className="text-right">Avg time</th></tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((r) => (
              <tr key={r.key}>
                <td className="py-1.5 pr-2">{label ? label(r.key) : r.key}</td>
                <td className="pr-2 text-right">{n(r.calls)}</td>
                <td className="pr-2 text-right">{n(r.failed)}</td>
                <td className="pr-2 text-right">{n(r.inputTokens)}</td>
                <td className="pr-2 text-right">{n(r.outputTokens)}</td>
                <td className="pr-2 text-right">{usd(r.costUsd)}</td>
                <td className="text-right">{(r.avgLatencyMs / 1000).toFixed(1)} s</td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={7} className="py-2 text-muted">No data.</td></tr>}
          </tbody>
        </table>
      </CardBody>
    </Card>
  )
}
