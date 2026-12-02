import { useState } from 'react'

import type { Impact } from '@/api/types'
import { PageHeader } from '@/components/ui/Card'
import { PageLoader } from '@/components/ui/Spinner'
import { ErrorState } from '@/components/ui/States'
import { RFP_STATUS } from '@/lib/rfp'
import { useImpact } from '@/pages/rfps/evaluation.api'
import { CountBars, Filters, num, pct, Stat } from './parts'

const ORIGIN_LABEL: Record<string, string> = { human: 'Written by people', ai_draft: 'AI draft', ai_refine: 'AI refinement', library_seed: 'From the content library' }

/** Dashboard → Usage and Impact (Phase 10, M16): figures computed from the platform's own records only. */
export function UsageImpactPage() {
  const [days, setDays] = useState(90)
  const [domain, setDomain] = useState('')
  const q = useImpact(days, domain)
  return (
    <>
      <PageHeader
        title="Usage and Impact"
        description="How the team uses the platform: RFP throughput, answer sources, review effort, library reuse and AI usage. Only RFPs in your business domains are counted."
        actions={<Filters days={days} setDays={setDays} domain={domain} setDomain={setDomain} periods={[30, 90, 180, 365]} />}
      />
      {q.isPending ? <PageLoader /> : q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : <ImpactView u={q.data} />}
    </>
  )
}

function ImpactView({ u }: { u: Impact }) {
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Throughput">
        <Stat label="RFPs created" value={num(u.rfpsCreated, 0)} hint={`${num(u.rfpsSubmitted, 0)} submitted`} />
        <Stat label="Days to submission" value={num(u.avgDaysToSubmission)} hint={`average · ${num(u.avgDaysToExtraction)} days until requirements were extracted`} />
        <Stat label="Answers written" value={num(u.answersWritten, 0)} hint={`${num(u.approvals, 0)} approved · ${num(u.sendBacks, 0)} sent back`} />
        <Stat label="Hours in review" value={num(u.avgHoursInReview)} hint="average from submit to decision" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Impact">
        <Stat label="Library reuse" value={pct(u.libraryReuseRate)} hint="of answers started from the content library" />
        <Stat label="Exports" value={num(u.exports, 0)} hint={`${num(u.exportsPublished, 0)} published`} />
        <Stat label="AI requests" value={num(u.aiCalls, 0)} hint={`${num(u.aiTokens, 0)} tokens · ${pct(u.aiLocalShare)} on the local model or cache`} />
        <Stat label="Cloud AI cost" value={`$${u.aiCostUsd.toFixed(2)}`} hint="Claude, billed" />
      </div>
      <div className="grid gap-6 xl:grid-cols-3">
        <CountBars title="RFPs by status" rows={u.statusCounts} label={(k) => RFP_STATUS[k]?.label ?? k} />
        <CountBars title="Answers by source" rows={u.answersByOrigin} label={(k) => ORIGIN_LABEL[k] ?? k} />
        <CountBars title="Top contributors" rows={u.topContributors} empty="No answers written in this period." />
      </div>
    </div>
  )
}
