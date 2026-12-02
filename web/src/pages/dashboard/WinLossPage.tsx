import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import type { WinLoss } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Card, CardBody, CardHeader, PageHeader } from '@/components/ui/Card'
import { PageLoader } from '@/components/ui/Spinner'
import { ErrorState } from '@/components/ui/States'
import { formatDate, OUTCOME_LABEL, PRICE_POSITION_LABEL, REASON_CODE_LABEL } from '@/lib/rfp'
import { useWinLoss } from '@/pages/rfps/evaluation.api'
import { BucketTable, CountBars, Filters, num, pct, Stat } from './parts'

const OUTCOME_TONE = { won: 'success', lost: 'danger', no_decision: 'neutral' } as const

/** Dashboard → Win-Loss Analysis (Phase 10, M15): recorded outcomes; win rate = won / (won + lost). */
export function WinLossPage() {
  const [days, setDays] = useState(365)
  const [domain, setDomain] = useState('')
  const q = useWinLoss(days, domain)
  return (
    <>
      <PageHeader
        title="Win-Loss Analysis"
        description="Outcomes recorded on submitted RFPs. The win rate counts won and lost RFPs; “no decision” is shown but left out of the rate."
        actions={<Filters days={days} setDays={setDays} domain={domain} setDomain={setDomain} periods={[90, 180, 365, 730]} />}
      />
      {q.isPending ? <PageLoader /> : q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : <WinLossView w={q.data} />}
    </>
  )
}

function WinLossView({ w }: { w: WinLoss }) {
  const t = w.totals
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Win-loss totals">
        <Stat label="Win rate" value={pct(t.winRate)} hint={`${t.won} won · ${t.lost} lost`} />
        <Stat label="No decision" value={num(t.noDecision, 0)} hint="cancelled or not awarded" />
        <Stat label="Bid-fit score, won" value={w.avgScorecardWon === null ? '—' : `${Math.round(w.avgScorecardWon)}%`} hint="average scorecard total" />
        <Stat label="Bid-fit score, lost" value={w.avgScorecardLost === null ? '—' : `${Math.round(w.avgScorecardLost)}%`} hint="average scorecard total" />
      </div>
      <div className="grid gap-6 xl:grid-cols-2">
        <CountBars title="Loss reasons" rows={w.lossReasons} label={(k) => REASON_CODE_LABEL[k] ?? k} empty="No loss reasons recorded." />
        <BucketTable title="By quarter" rows={w.byQuarter} />
        <BucketTable title="By proposal type" rows={w.byProposalType} />
        <BucketTable title="By competitor" rows={w.byCompetitor} />
        <BucketTable title="By our price position" rows={w.byPricePosition} label={(k) => PRICE_POSITION_LABEL[k] ?? k} />
        <BucketTable title="By customer" rows={w.byCustomer} />
      </div>
      {w.byDomain.length > 1 && <BucketTable title="By business domain" rows={w.byDomain} />}
      <Card>
        <CardHeader title="Recent outcomes" />
        <CardBody className="overflow-x-auto">
          <table className="w-full text-sm" aria-label="Recent outcomes">
            <thead className="text-left text-xs text-muted uppercase">
              <tr><th className="py-1 pr-2">RFP</th><th className="pr-2">Customer</th><th className="pr-2">Outcome</th><th className="pr-2">Reason</th><th className="pr-2">Competitor</th><th className="pr-2 text-right">Bid-fit</th><th className="text-right">Recorded</th></tr>
            </thead>
            <tbody className="divide-y divide-border">
              {w.recent.map((r) => (
                <tr key={r.rfpId}>
                  <td className="py-1.5 pr-2"><Link to="/rfps/$rfpId" params={{ rfpId: r.rfpId }} className="text-brand hover:underline">{r.title}</Link></td>
                  <td className="pr-2">{r.customer ?? '—'}</td>
                  <td className="pr-2"><Badge tone={OUTCOME_TONE[r.outcome as keyof typeof OUTCOME_TONE] ?? 'neutral'}>{OUTCOME_LABEL[r.outcome] ?? r.outcome}</Badge></td>
                  <td className="pr-2">{r.reasonCode ? REASON_CODE_LABEL[r.reasonCode] ?? r.reasonCode : '—'}</td>
                  <td className="pr-2">{r.competitor ?? '—'}</td>
                  <td className="pr-2 text-right tabular-nums">{r.scorecardTotal === null ? '—' : `${Math.round(r.scorecardTotal)}%`}</td>
                  <td className="text-right">{r.outcomeAt ? formatDate(r.outcomeAt) : '—'}</td>
                </tr>
              ))}
              {w.recent.length === 0 && <tr><td colSpan={7} className="py-2 text-muted">No outcomes recorded in this period.</td></tr>}
            </tbody>
          </table>
        </CardBody>
      </Card>
    </div>
  )
}
