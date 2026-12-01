import { useEffect, useState } from 'react'

import { ApiError } from '@/api/client'
import type { RfpDetail } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Spinner } from '@/components/ui/Spinner'
import { ErrorState } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime } from '@/lib/cn'
import { useRfpGuideline, useSaveRfpGuideline } from '@/pages/library/library.api'

const SNIPPETS = [
  'Write in British English, as Yokogawa.',
  'Prefer approved library content; state clearly when information is missing instead of assuming.',
  'Assume the latest product release unless the tender names a version.',
  'Keep each answer under 200 words unless the requirement asks for detail.',
]

/** Emplay RFP Settings tab: response guidelines injected into every later AI draft and refinement (not retroactive). */
export function RfpSettingsTab({ rfp }: { rfp: RfpDetail }) {
  const toast = useToast()
  const g = useRfpGuideline(rfp.id)
  const save = useSaveRfpGuideline(rfp.id)
  const [text, setText] = useState('')
  useEffect(() => setText(g.data?.text ?? ''), [g.data?.text])
  if (g.isPending) return <Card><div className="p-10 text-center"><Spinner className="text-brand" /></div></Card>
  if (g.isError) return <Card><ErrorState error={g.error} onRetry={() => void g.refetch()} /></Card>
  const canEdit = g.data.canEdit
  return (
    <Card>
      <CardHeader
        title="Response guidelines"
        description="Sent with every AI draft and refinement for this RFP (as a separate, delimited instruction). Changes apply to later drafts only."
        actions={<span className="flex items-center gap-2"><Badge tone="neutral">v{g.data.version}</Badge>{g.data.source === 'domain_default' && <Badge tone="info">From domain default</Badge>}</span>}
      />
      <CardBody className="space-y-3">
        <textarea aria-label="Response guidelines" rows={8} maxLength={2000} disabled={!canEdit} value={text} onChange={(e) => setText(e.target.value)}
          className="block w-full rounded-md border border-border px-3 py-2 text-sm" placeholder="e.g. answer as Yokogawa Middle East; quote standards by number; never commit to delivery dates." />
        {canEdit && (
          <div className="flex flex-wrap gap-1.5" aria-label="Quick add">
            {SNIPPETS.map((s) => (
              <button key={s} type="button" className="rounded border border-border px-2 py-0.5 text-xs hover:bg-slate-50" onClick={() => setText((t) => (t ? `${t}\n${s}` : s).slice(0, 2000))}>+ {s}</button>
            ))}
          </div>
        )}
        <div className="flex items-center justify-between text-xs text-muted">
          <span>{text.length} / 2000{g.data.updatedAt ? ` · last saved ${formatDateTime(g.data.updatedAt)}${g.data.updatedBy ? ` by ${g.data.updatedBy.displayName}` : ''}` : ''}</span>
          {canEdit && (
            <Button size="sm" loading={save.isPending} disabled={text === g.data.text}
              onClick={() => save.mutate(text, { onSuccess: () => toast.success('Guidelines saved.'), onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Failed.') })}>
              Save guidelines
            </Button>
          )}
        </div>
      </CardBody>
    </Card>
  )
}
