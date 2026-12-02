import { AlertTriangle, Bot, FileText, RefreshCw, Sparkles } from 'lucide-react'

import { ApiError } from '@/api/client'
import type { RfpDetail, SummaryData, SummaryOut } from '@/api/types'
import { CitationChips, SourceViewerProvider } from '@/components/rfp/Citations'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState, InlineError } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime } from '@/lib/cn'
import { OUTCOME_LABEL, PRICE_POSITION_LABEL, REASON_CODE_LABEL } from '@/lib/rfp'
import { isBusy, useRefreshSummary, useSummary } from './summary.api'
import { TeamCard } from './TeamCard'
import { ScorecardCard } from './ScorecardCard'
import { useAuth } from '@/auth/AuthProvider'
import { ReviewHistoryCard } from '@/pages/collab/ReviewCards'

const SOLICITATION_LABELS: [string, string][] = [
  ['rfpNumber', 'RFP number'],
  ['issuer', 'Issuer'],
  ['contact', 'Contact'],
  ['tenderType', 'Type'],
  ['vertical', 'Vertical'],
  ['estimatedValue', 'Estimated value'],
  ['submissionDeadline', 'Submission deadline'],
  ['evaluationMethod', 'Evaluation method'],
  ['periodOfPerformance', 'Period of performance'],
]

/** Emplay Summary tab: AI summary of the tender with page citations, plus RFP information and team. */
export function SummaryTab({ rfp }: { rfp: RfpDetail }) {
  const summary = useSummary(rfp.id)
  const { me } = useAuth()
  const dealReview = !!me?.featureFlags?.dealReview
  return (
    <SourceViewerProvider rfpId={rfp.id}>
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {summary.isPending ? (
            <Card><div className="p-10 text-center"><Spinner className="text-brand" /></div></Card>
          ) : summary.isError ? (
            <Card><ErrorState error={summary.error} onRetry={() => void summary.refetch()} /></Card>
          ) : (
            <AiSummary rfp={rfp} s={summary.data} />
          )}
          <RfpInformation rfp={rfp} />
        </div>
        <div className="space-y-6">
          {dealReview && <ScorecardCard rfpId={rfp.id} />}
          <TeamCard rfp={rfp} />
          <ReviewHistoryCard rfpId={rfp.id} />
        </div>
      </div>
    </SourceViewerProvider>
  )
}

function ProcessingBanner({ s }: { s: SummaryOut }) {
  const p = s.processing
  const busy = isBusy(s)
  if (!busy && !p.filesFailed) return null
  return (
    <div role="status" className={`flex items-start gap-3 rounded-md border px-4 py-3 text-sm ${busy ? 'border-sky-200 bg-sky-50 text-sky-900' : 'border-amber-200 bg-amber-50 text-amber-900'}`}>
      {busy ? <Spinner size="sm" className="mt-0.5" /> : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />}
      <div>
        {busy ? (
          <>
            <div className="font-medium">
              {p.filesPending > 0 ? `Reading tender documents… ${p.filesParsed} of ${p.filesTotal} processed` : s.status === 'running' || s.status === 'pending' ? 'Generating the AI summary…' : 'Processing…'}
            </div>
            <div className="text-xs opacity-80">This page updates automatically.</div>
          </>
        ) : (
          <div>{p.filesFailed} file(s) could not be processed. See the Assets tab for details.</div>
        )}
      </div>
    </div>
  )
}

function AiSummary({ rfp, s }: { rfp: RfpDetail; s: SummaryOut }) {
  const toast = useToast()
  const refresh = useRefreshSummary(rfp.id)
  const canRefresh = rfp.capabilities.canEdit && s.aiEnabled && !isBusy(s)
  const data = s.status === 'ready' || (s.data && s.status !== 'running') ? (s.data as unknown as SummaryData | null) : null

  const header = (
    <CardHeader
      title="Executive summary"
      description={
        s.generatedAt ? (
          <span className="flex items-center gap-1 text-xs"><Bot className="h-3.5 w-3.5" aria-hidden /> AI-generated {formatDateTime(s.generatedAt)}{s.model ? ` · ${s.model}` : ''} — verify against the cited pages</span>
        ) : undefined
      }
      actions={
        canRefresh && (
          <Button
            size="sm"
            variant="secondary"
            icon={s.status === 'none' ? <Sparkles className="h-4 w-4" /> : <RefreshCw className="h-4 w-4" />}
            loading={refresh.isPending}
            onClick={() => refresh.mutate(undefined, { onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Could not start the summary.') })}
          >
            {s.status === 'none' ? 'Generate summary' : 'Refresh'}
          </Button>
        )
      }
    />
  )

  return (
    <>
      <ProcessingBanner s={s} />
      <Card>
        {header}
        <CardBody className="space-y-3">
          {!s.aiEnabled ? (
            <EmptyState icon={<Bot className="h-8 w-8" aria-hidden />} title="AI is not enabled" description="An administrator has not enabled the AI provider for this deployment, so no summary is generated. Documents are still processed and searchable." />
          ) : s.status === 'failed' && !data ? (
            <InlineError message={`The summary could not be generated: ${s.error ?? 'unknown error'}`} />
          ) : !data ? (
            isBusy(s) ? (
              <p className="text-sm text-muted">The summary will appear here when processing finishes.</p>
            ) : (
              <EmptyState icon={<FileText className="h-8 w-8" aria-hidden />} title="No summary yet" description={rfp.files.length ? 'Generate a summary from the processed tender documents.' : 'Upload the main tender document on the Assets tab first.'} />
            )
          ) : (
            <>
              {s.status === 'failed' && <InlineError message={`The latest refresh failed: ${s.error ?? 'unknown error'}. Showing the previous summary.`} />}
              {s.truncated && <InlineError message="The tender is very long: this summary is based on the first part of the documents only." />}
              <p className="text-sm leading-relaxed text-ink">
                {data.executiveSummary.text || <span className="text-muted italic">Not stated</span>}
                <CitationChips citations={data.executiveSummary.citations} />
              </p>
              {s.droppedCitations > 0 && <p className="text-xs text-muted">{s.droppedCitations} unverifiable page reference(s) were removed.</p>}
            </>
          )}
        </CardBody>
      </Card>
      {data && <SummarySections data={data} />}
    </>
  )
}

function SummarySections({ data }: { data: SummaryData }) {
  return (
    <>
      <Card>
        <CardHeader title="Solicitation" />
        <CardBody>
          <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
            {SOLICITATION_LABELS.map(([key, label]) => {
              const f = data.solicitation[key]
              return (
                <div key={key}>
                  <dt className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{label}</dt>
                  <dd className={f?.value ? 'text-ink' : 'text-muted italic'}>
                    {f?.value ?? 'Not stated'}
                    {f && <CitationChips citations={f.citations} />}
                  </dd>
                </div>
              )
            })}
          </dl>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Compliance requirements" description="Mandatory certifications, standards and qualification gates." />
        <CardBody>
          {data.complianceRequirements.length ? (
            <ul className="list-disc space-y-1.5 pl-5 text-sm text-ink">
              {data.complianceRequirements.map((c, i) => (
                <li key={i}>{c.text}<CitationChips citations={c.citations} /></li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted italic">None stated.</p>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Key dates & milestones" />
        {data.keyDates.length ? (
          <table className="w-full text-sm">
            <thead className="border-b border-border bg-slate-50 text-left text-[11px] tracking-wider text-slate-500 uppercase">
              <tr><th className="px-5 py-2">Milestone</th><th className="px-5 py-2">Date (as written)</th><th className="px-5 py-2">Source</th></tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.keyDates.map((d, i) => (
                <tr key={i}>
                  <td className="px-5 py-2.5 font-medium text-ink">{d.label}</td>
                  <td className="px-5 py-2.5">{d.dateText}</td>
                  <td className="px-5 py-2.5"><CitationChips citations={d.citations} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <CardBody><p className="text-sm text-muted italic">No dates stated.</p></CardBody>
        )}
      </Card>

      <Card>
        <CardHeader title="Requirement highlights" description="Key requirements per top-level section, classified mandatory or good to have." />
        {data.highlights.length ? (
          <table className="w-full text-sm">
            <thead className="border-b border-border bg-slate-50 text-left text-[11px] tracking-wider text-slate-500 uppercase">
              <tr><th className="w-1/4 px-5 py-2">Section</th><th className="px-5 py-2">Key requirements</th></tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.highlights.map((h, i) => (
                <tr key={i} className="align-top">
                  <td className="px-5 py-3 font-medium text-ink">{h.section}</td>
                  <td className="px-5 py-3">
                    <ul className="space-y-1.5">
                      {h.bullets.map((b, j) => (
                        <li key={j} className="flex items-start justify-between gap-3">
                          <span>{b.text}<CitationChips citations={b.citations} /></span>
                          <Badge tone={b.type === 'mandatory' ? 'danger' : 'neutral'} className="shrink-0">{b.type === 'mandatory' ? 'Mandatory' : 'Good to have'}</Badge>
                        </li>
                      ))}
                    </ul>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <CardBody><p className="text-sm text-muted italic">No highlights.</p></CardBody>
        )}
      </Card>
    </>
  )
}

function RfpInformation({ rfp }: { rfp: RfpDetail }) {
  return (
    <Card>
      <CardHeader title="RFP information" description="Entered when the RFP was created." />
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
            ...(rfp.outcome
              ? [
                  ['Outcome details', [rfp.outcomeReasonCode && REASON_CODE_LABEL[rfp.outcomeReasonCode], rfp.outcomeCompetitor && `Competitor: ${rfp.outcomeCompetitor}`, rfp.outcomePricePosition && `Price: ${PRICE_POSITION_LABEL[rfp.outcomePricePosition]}`].filter(Boolean).join(' · ') || null],
                ]
              : []),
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
  )
}

