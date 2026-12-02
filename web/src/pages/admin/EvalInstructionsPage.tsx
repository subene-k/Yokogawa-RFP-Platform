import { Plus, Scale, Trash2 } from 'lucide-react'
import { useState } from 'react'

import { ApiError } from '@/api/client'
import type { CriteriaIn, CriteriaSet } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader, PageHeader } from '@/components/ui/Card'
import { Input, Select } from '@/components/ui/Field'
import { PageLoader } from '@/components/ui/Spinner'
import { EmptyState, ErrorState, InlineError } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime } from '@/lib/cn'
import { useCriteria, useCriteriaVersions, useSaveCriteria } from '@/pages/rfps/evaluation.api'

type Draft = CriteriaIn['criteria'][number] & { key: string }

const COLORS = ['#2563eb', '#16a34a', '#9333ea', '#ea580c', '#dc2626', '#0891b2', '#ca8a04']
let seq = 0
const newKey = () => `c${++seq}`

const toDraft = (set: CriteriaSet): Draft[] =>
  set.criteria.map((c) => ({
    key: newKey(),
    name: c.name,
    description: c.description,
    weight: c.weight,
    minScore: c.minScore,
    maxScore: c.maxScore,
    color: c.color,
    pillars: c.pillars.map((p) => ({ name: p.name, description: p.description })),
  }))

/** Settings → RFP Eval Instructions (Phase 10, M14): bid-fit criteria per business domain, versioned, weights total 100 %. */
export function EvalInstructionsPage() {
  const { me } = useAuth()
  const domains = me?.domains ?? []
  const [domain, setDomain] = useState(domains[0]?.code ?? '')
  const q = useCriteria(domain)
  return (
    <>
      <PageHeader
        title="RFP Eval Instructions"
        description="Criteria and pillars used to score whether to bid on an RFP. Each save creates a new version; existing scorecards keep their version until someone switches."
        actions={
          domains.length > 1 && (
            <Select aria-label="Criteria for business domain" value={domain} onChange={(e) => setDomain(e.target.value)} className="w-56">
              {domains.map((d) => <option key={d.code} value={d.code}>{d.code} — {d.name}</option>)}
            </Select>
          )
        }
      />
      {!domain ? (
        <EmptyState title="No business domain" description="You are not a member of any business domain." />
      ) : q.isPending ? (
        <PageLoader />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : (
        <div className="space-y-6">
          <CriteriaEditor key={`${domain}-${q.data.id}`} domain={domain} set={q.data} />
          <VersionsCard domain={domain} />
        </div>
      )}
    </>
  )
}

function CriteriaEditor({ domain, set }: { domain: string; set: CriteriaSet }) {
  const toast = useToast()
  const save = useSaveCriteria(domain)
  const [rows, setRows] = useState<Draft[]>(() => toDraft(set))
  const [note, setNote] = useState('')
  const [error, setError] = useState<string | null>(null)
  const total = rows.reduce((s, r) => s + (Number(r.weight) || 0), 0)
  const totalOk = Math.abs(total - 100) <= 0.01
  const edit = set.canEdit
  const patch = (key: string, p: Partial<Draft>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...p } : r)))

  const distribute = () => {
    if (!rows.length) return
    const each = Math.floor((100 / rows.length) * 100) / 100
    const rest = Math.round((100 - each * rows.length) * 100) / 100
    setRows((rs) => rs.map((r, i) => ({ ...r, weight: i === 0 ? Math.round((each + rest) * 100) / 100 : each })))
  }

  const submit = () => {
    setError(null)
    const criteria = rows.map((r) => ({
      description: r.description,
      minScore: r.minScore,
      maxScore: r.maxScore,
      color: r.color,
      name: r.name.trim(),
      weight: Number(r.weight),
      pillars: r.pillars.filter((p) => p.name.trim()).map((p) => ({ ...p, name: p.name.trim() })),
    }))
    if (criteria.some((c) => !c.name)) return setError('Every criterion needs a name.')
    if (criteria.some((c) => !c.pillars.length)) return setError('Every criterion needs at least one pillar.')
    save.mutate(
      { criteria, note: note.trim() || null },
      { onSuccess: (d) => toast.success(`Saved as version ${d.versionNo}.`), onError: (e) => setError(e instanceof ApiError ? e.message : 'Save failed.') },
    )
  }

  return (
    <Card>
      <CardHeader
        title={`Criteria — ${set.domainCode} · version ${set.versionNo}`}
        description={edit ? 'Weights must total 100%. Pillars are scored on each criterion’s scale; a criterion’s score is the average of its pillars.' : 'Read only: changing the criteria needs the Manage settings permission.'}
        actions={
          <span className={`text-sm font-semibold ${totalOk ? 'text-green-700' : 'text-red-700'}`} role="status" aria-label="Weights total">
            Total {Math.round(total * 100) / 100}%
          </span>
        }
      />
      <CardBody className="space-y-4">
        {rows.map((r) => (
          <fieldset key={r.key} disabled={!edit} className="space-y-2 rounded-md border border-border p-3" aria-label={`Criterion ${r.name || 'new'}`}>
            <div className="grid gap-2 md:grid-cols-[2fr_6rem_5rem_5rem_4rem_auto]">
              <Input aria-label="Criterion name" maxLength={120} value={r.name} onChange={(e) => patch(r.key, { name: e.target.value })} placeholder="Criterion name" />
              <Input aria-label="Weight %" type="number" min={0} max={100} step="0.01" value={r.weight} onChange={(e) => patch(r.key, { weight: e.target.value === '' ? 0 : Number(e.target.value) })} />
              <Input aria-label="Minimum score" type="number" min={0} value={r.minScore} onChange={(e) => patch(r.key, { minScore: Number(e.target.value) })} />
              <Input aria-label="Maximum score" type="number" min={1} value={r.maxScore} onChange={(e) => patch(r.key, { maxScore: Number(e.target.value) })} />
              <input aria-label="Colour" type="color" value={r.color} onChange={(e) => patch(r.key, { color: e.target.value })} className="h-10 w-full rounded-md border border-border" />
              {edit && <Button variant="ghost" aria-label={`Remove ${r.name || 'criterion'}`} icon={<Trash2 className="h-4 w-4" />} onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))} />}
            </div>
            <Input aria-label="Criterion description" maxLength={1000} value={r.description ?? ''} onChange={(e) => patch(r.key, { description: e.target.value || null })} placeholder="What this criterion measures (optional)" />
            <div className="space-y-1.5 pl-4">
              {r.pillars.map((p, i) => (
                <div key={i} className="grid gap-2 md:grid-cols-[1fr_2fr_auto]">
                  <Input aria-label="Pillar name" maxLength={120} value={p.name} placeholder={`Pillar ${i + 1}`} onChange={(e) => patch(r.key, { pillars: r.pillars.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)) })} />
                  <Input aria-label="Pillar guidance" maxLength={1000} value={p.description ?? ''} placeholder="Scoring guidance (optional)" onChange={(e) => patch(r.key, { pillars: r.pillars.map((x, j) => (j === i ? { ...x, description: e.target.value || null } : x)) })} />
                  {edit && <Button variant="ghost" size="sm" aria-label={`Remove pillar ${p.name || i + 1}`} icon={<Trash2 className="h-4 w-4" />} onClick={() => patch(r.key, { pillars: r.pillars.filter((_, j) => j !== i) })} />}
                </div>
              ))}
              {edit && <Button size="sm" variant="ghost" icon={<Plus className="h-4 w-4" />} onClick={() => patch(r.key, { pillars: [...r.pillars, { name: '', description: null }] })}>Add pillar</Button>}
            </div>
          </fieldset>
        ))}
        {edit && (
          <>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" icon={<Plus className="h-4 w-4" />} onClick={() => setRows((rs) => [...rs, { key: newKey(), name: '', description: null, weight: 0, minScore: 0, maxScore: 10, color: COLORS[rs.length % COLORS.length] ?? '#2563eb', pillars: [{ name: '', description: null }] }])}>
                Add criterion
              </Button>
              <Button size="sm" variant="secondary" icon={<Scale className="h-4 w-4" />} onClick={distribute}>Distribute weights evenly</Button>
            </div>
            <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4">
              <Input aria-label="Change note" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What changed (optional)" className="max-w-md" />
              <Button loading={save.isPending} disabled={!totalOk || !rows.length} onClick={submit}>Save as new version</Button>
            </div>
            <InlineError message={error} />
          </>
        )}
      </CardBody>
    </Card>
  )
}

function VersionsCard({ domain }: { domain: string }) {
  const q = useCriteriaVersions(domain)
  return (
    <Card>
      <CardHeader title="Versions" />
      <CardBody>
        {q.isPending ? <PageLoader /> : q.isError ? <ErrorState error={q.error} /> : (
          <ul className="divide-y divide-border text-sm" aria-label="Criteria versions">
            {q.data.map((v) => (
              <li key={v.id} className="flex flex-wrap items-center gap-3 py-2">
                <span className="font-medium">Version {v.versionNo}</span>
                {v.isCurrent && <Badge tone="success">Current</Badge>}
                <span className="text-muted">{formatDateTime(v.createdAt)}</span>
                <span className="text-muted">{v.criteria.map((c) => `${c.name} ${c.weight}%`).join(' · ')}</span>
                {v.note && <span className="italic">{v.note}</span>}
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  )
}
