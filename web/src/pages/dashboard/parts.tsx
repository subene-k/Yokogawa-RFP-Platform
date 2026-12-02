import type { ReactNode } from 'react'

import type { CountRow, WinLossBucket } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Select } from '@/components/ui/Field'

export const pct = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${Math.round(v * 100)}%`)
export const num = (v: number | null | undefined, digits = 1) => (v === null || v === undefined ? '—' : Number(v.toFixed(digits)).toLocaleString())

export function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card>
      <CardBody>
        <div className="text-xs font-semibold tracking-wide text-muted uppercase">{label}</div>
        <div className="mt-1 text-2xl font-bold text-ink">{value}</div>
        {hint && <div className="text-xs text-muted">{hint}</div>}
      </CardBody>
    </Card>
  )
}

/** Period and business-domain filters shared by the dashboards. */
export function Filters({ days, setDays, domain, setDomain, periods }: { days: number; setDays: (d: number) => void; domain: string; setDomain: (d: string) => void; periods: number[] }) {
  const { me } = useAuth()
  const domains = me?.domains ?? []
  return (
    <div className="flex flex-wrap gap-2">
      {domains.length > 1 && (
        <Select aria-label="Filter by business domain" value={domain} onChange={(e) => setDomain(e.target.value)} className="w-48">
          <option value="">All my domains</option>
          {domains.map((d) => <option key={d.code} value={d.code}>{d.code}</option>)}
        </Select>
      )}
      <Select aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))} className="w-40">
        {periods.map((d) => <option key={d} value={d}>{d >= 365 ? `Last ${Math.round(d / 365)} year${d >= 730 ? 's' : ''}` : `Last ${d} days`}</option>)}
      </Select>
    </div>
  )
}

/** Horizontal bars for a list of counts. */
export function CountBars({ title, rows, label, empty = 'No data in this period.' }: { title: string; rows: CountRow[]; label?: (k: string) => string; empty?: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value))
  return (
    <Card>
      <CardHeader title={title} />
      <CardBody>
        {rows.length === 0 ? <p className="text-sm text-muted">{empty}</p> : (
          <ul className="space-y-1.5 text-sm" aria-label={title}>
            {rows.map((r) => (
              <li key={r.key} className="grid grid-cols-[minmax(6rem,12rem)_1fr_3rem] items-center gap-2">
                <span className="truncate" title={label ? label(r.key) : r.key}>{label ? label(r.key) : r.key}</span>
                <span className="h-3 rounded bg-brand/80" style={{ width: `${Math.max(2, (r.value / max) * 100)}%` }} />
                <span className="text-right tabular-nums">{r.value.toLocaleString()}</span>
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  )
}

/** Won / lost / no decision per group with win rate. */
export function BucketTable({ title, rows, label, extra }: { title: string; rows: WinLossBucket[]; label?: (k: string) => string; extra?: ReactNode }) {
  return (
    <Card>
      <CardHeader title={title} actions={extra} />
      <CardBody className="overflow-x-auto">
        <table className="w-full text-sm" aria-label={title}>
          <thead className="text-left text-xs text-muted uppercase">
            <tr><th className="py-1 pr-2">Name</th><th className="pr-2 text-right">Won</th><th className="pr-2 text-right">Lost</th><th className="pr-2 text-right">No decision</th><th className="text-right">Win rate</th></tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((r) => (
              <tr key={r.key}>
                <td className="py-1.5 pr-2">{label ? label(r.key) : r.key}</td>
                <td className="pr-2 text-right tabular-nums">{r.won}</td>
                <td className="pr-2 text-right tabular-nums">{r.lost}</td>
                <td className="pr-2 text-right tabular-nums">{r.noDecision}</td>
                <td className="text-right tabular-nums">{pct(r.winRate)}</td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={5} className="py-2 text-muted">No outcomes recorded in this period.</td></tr>}
          </tbody>
        </table>
      </CardBody>
    </Card>
  )
}
