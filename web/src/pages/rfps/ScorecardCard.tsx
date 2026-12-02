import { Pencil, Sparkles } from 'lucide-react'
import { useState } from 'react'

import { ApiError } from '@/api/client'
import type { PillarScore, Scorecard } from '@/api/types'
import { Badge, type Tone } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { ErrorState } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { DECISION_LABEL } from '@/lib/rfp'
import { useSaveScorecard, useScorecard, useSuggestScorecard } from './evaluation.api'

const DECISION_TONE: Record<string, Tone> = { undecided: 'neutral', bid: 'success', no_bid: 'danger' }
const errText = (e: unknown) => (e instanceof ApiError ? e.message : 'Failed.')

/** Bid / no-bid scorecard (Phase 10): pillar scores against the domain's RFP Eval Instructions, weighted total, decision. */
export function ScorecardCard({ rfpId }: { rfpId: string }) {
  const q = useScorecard(rfpId)
  const suggest = useSuggestScorecard(rfpId)
  const toast = useToast()
  const [editing, setEditing] = useState(false)
  if (q.isPending) return <Card><div className="p-6 text-center"><Spinner className="text-brand" /></div></Card>
  if (q.isError) return <Card><ErrorState error={q.error} onRetry={() => void q.refetch()} /></Card>
  const sc = q.data
  const scored = Object.values(sc.scores).filter((s) => s.score !== null && s.score !== undefined).length
  const pillars = sc.criteria.criteria.reduce((n, c) => n + c.pillars.length, 0)
  return (
    <Card>
      <CardHeader
        title="Bid / no-bid"
        description={`Scored against RFP Eval Instructions v${sc.criteria.versionNo} (${sc.criteria.domainCode}).`}
        actions={<Badge tone={DECISION_TONE[sc.decision] ?? 'neutral'}>{DECISION_LABEL[sc.decision] ?? sc.decision}</Badge>}
      />
      <CardBody className="space-y-3">
        <div className="flex items-baseline justify-between">
          <span className="text-3xl font-bold text-ink" aria-label="Bid-fit score">{sc.total === null ? '—' : `${Math.round(sc.total)}%`}</span>
          <span className="text-xs text-muted">{scored} of {pillars} pillars scored</span>
        </div>
        <ul className="space-y-2 text-sm" aria-label="Score per criterion">
          {sc.criteria.criteria.map((c) => {
            const t = sc.criterionTotals[c.id]
            return (
              <li key={c.id}>
                <div className="flex justify-between gap-2"><span>{c.name} <span className="text-xs text-muted">({c.weight}%)</span></span><span>{t === null || t === undefined ? '—' : `${Math.round(t)}%`}</span></div>
                <div className="mt-1 h-1.5 rounded bg-slate-100"><div className="h-1.5 rounded" style={{ width: `${t ?? 0}%`, background: c.color }} /></div>
              </li>
            )
          })}
        </ul>
        {sc.notes && <p className="text-sm whitespace-pre-wrap text-ink">{sc.notes}</p>}
        {sc.newerCriteria && <p className="text-xs text-amber-800">Newer eval criteria exist. Edit the scorecard to switch to them.</p>}
        {sc.aiModel && <p className="text-xs text-muted">Some scores were suggested by AI ({sc.aiModel}); check them before deciding.</p>}
        {sc.canEdit && (
          <div className="flex flex-wrap gap-2 border-t border-border pt-3">
            <Button size="sm" variant="secondary" icon={<Pencil className="h-4 w-4" />} onClick={() => setEditing(true)}>Score</Button>
            {!sc.complete && (
              <Button
                size="sm"
                variant="ghost"
                icon={<Sparkles className="h-4 w-4" />}
                loading={suggest.isPending}
                onClick={() => suggest.mutate(undefined, { onSuccess: () => toast.success('AI suggested scores for the pillars nobody scored yet.'), onError: (e) => toast.error(errText(e)) })}
              >
                Suggest with AI
              </Button>
            )}
          </div>
        )}
      </CardBody>
      {editing && <ScorecardModal sc={sc} onClose={() => setEditing(false)} />}
    </Card>
  )
}

function ScorecardModal({ sc, onClose }: { sc: Scorecard; onClose: () => void }) {
  const save = useSaveScorecard(sc.rfpId)
  const toast = useToast()
  const [scores, setScores] = useState<Record<string, PillarScore>>(sc.scores)
  const [decision, setDecision] = useState(sc.decision)
  const [notes, setNotes] = useState(sc.notes ?? '')
  const [useCurrent, setUseCurrent] = useState(false)
  const set = (id: string, patch: Partial<PillarScore>) => setScores((s) => ({ ...s, [id]: { ...s[id], ...patch, source: 'human' } }))
  return (
    <Modal
      open
      size="xl"
      onOpenChange={(o) => !o && onClose()}
      title="Bid / no-bid scorecard"
      description="Score each pillar; the total is the weighted average of the criteria. Scores marked AI are suggestions until you change them."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            loading={save.isPending}
            onClick={() =>
              save.mutate(
                { version: sc.version, scores, decision, notes: notes || null, useCurrentCriteria: useCurrent },
                { onSuccess: () => { toast.success('Scorecard saved.'); onClose() }, onError: (e) => toast.error(errText(e)) },
              )
            }
          >
            Save
          </Button>
        </>
      }
    >
      <div className="space-y-5">
        {sc.newerCriteria && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={useCurrent} onChange={(e) => setUseCurrent(e.target.checked)} />
            Switch to the newest eval criteria (scores of pillars that no longer exist are dropped)
          </label>
        )}
        {sc.criteria.criteria.map((c) => (
          <fieldset key={c.id} className="rounded-md border border-border p-3">
            <legend className="px-1 text-sm font-semibold text-ink">{c.name} · {c.weight}% · score {c.minScore}–{c.maxScore}</legend>
            {c.description && <p className="mb-2 text-xs text-muted">{c.description}</p>}
            <div className="space-y-2">
              {c.pillars.map((p) => {
                const ps = scores[p.id] ?? { source: 'human' }
                return (
                  <div key={p.id} className="grid items-start gap-2 sm:grid-cols-[1fr_6rem_2fr]">
                    <div className="pt-2 text-sm">
                      {p.name} {ps.source === 'ai' && ps.score !== null && ps.score !== undefined && <Badge tone="info">AI</Badge>}
                      {p.description && <div className="text-xs text-muted">{p.description}</div>}
                    </div>
                    <Input
                      type="number"
                      aria-label={`Score for ${p.name}`}
                      min={c.minScore}
                      max={c.maxScore}
                      value={ps.score ?? ''}
                      onChange={(e) => set(p.id, { score: e.target.value === '' ? null : Number(e.target.value) })}
                    />
                    <Input aria-label={`Rationale for ${p.name}`} maxLength={2000} value={ps.rationale ?? ''} placeholder="Why (optional)" onChange={(e) => set(p.id, { rationale: e.target.value || null })} />
                  </div>
                )
              })}
            </div>
          </fieldset>
        ))}
        <div className="grid gap-3 sm:grid-cols-[12rem_1fr]">
          <Select aria-label="Decision" value={decision} onChange={(e) => setDecision(e.target.value)}>
            {Object.entries(DECISION_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <textarea aria-label="Decision notes" rows={2} maxLength={4000} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Decision notes (optional)" className="block w-full rounded-md border border-border px-3 py-2 text-sm" />
        </div>
      </div>
    </Modal>
  )
}
