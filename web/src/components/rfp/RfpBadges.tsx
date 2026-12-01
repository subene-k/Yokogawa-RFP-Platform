import { Badge } from '@/components/ui/Badge'
import { dueLabel, OUTCOME_LABEL, RFP_STATUS } from '@/lib/rfp'

export function RfpStatusBadge({ status, outcome }: { status: string; outcome?: string | null }) {
  const s = RFP_STATUS[status] ?? { label: status, tone: 'neutral' as const }
  return (
    <span className="inline-flex items-center gap-1">
      <Badge tone={s.tone}>{s.label}</Badge>
      {outcome && <Badge tone={outcome === 'won' ? 'success' : outcome === 'lost' ? 'danger' : 'neutral'}>{OUTCOME_LABEL[outcome] ?? outcome}</Badge>}
    </span>
  )
}

export function DueBadge({ dueAt }: { dueAt: string | null | undefined }) {
  const d = dueLabel(dueAt)
  if (!d) return <span className="text-xs text-muted">No deadline</span>
  return <Badge tone={d.tone}>{d.text}</Badge>
}

export function DomainBadge({ code }: { code: string }) {
  return <Badge tone="brand">{code}</Badge>
}
