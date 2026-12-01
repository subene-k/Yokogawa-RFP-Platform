import { Plus } from 'lucide-react'
import { useEffect, useState } from 'react'

import { ApiError } from '@/api/client'
import { useAuth } from '@/auth/AuthProvider'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader, PageHeader } from '@/components/ui/Card'
import { Input, Select } from '@/components/ui/Field'
import { useToast } from '@/components/ui/Toast'
import { useDomainGuideline, useSaveDomainGuideline, useTaxonomy, useTaxonomyAction } from '@/pages/library/library.api'

/** Tag vocabulary (Emplay M20): auto-tagging picks only from these values; values are for all domains or one. */
export function TagVocabularyCard() {
  const toast = useToast()
  const { me } = useAuth()
  const tax = useTaxonomy(true)
  const act = useTaxonomyAction()
  const [dim, setDim] = useState('')
  const [value, setValue] = useState('')
  const [domain, setDomain] = useState('')
  const onError = (e: unknown) => toast.error(e instanceof ApiError ? e.message : 'The change could not be saved.')
  return (
    <Card>
      <CardHeader title="Tag vocabulary" description="AI tagging of library content may only pick these values. Deactivated values stay on items already tagged." />
      <CardBody className="space-y-4">
        {(tax.data ?? []).map((d) => (
          <div key={d.key}>
            <div className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">{d.label}</div>
            <div className="flex flex-wrap gap-1.5">
              {d.values.map((v) => (
                <button key={v.id} type="button" title={v.isActive ? 'Click to deactivate' : 'Click to reactivate'}
                  onClick={() => act.mutate({ kind: 'active', id: v.id, active: !v.isActive }, { onError })}
                  className={`rounded border px-2 py-0.5 text-xs ${v.isActive ? 'border-border bg-white' : 'border-dashed border-slate-300 text-slate-400 line-through'}`}>
                  {v.value}{v.domainCode ? <span className="ml-1 text-[10px] text-muted">({v.domainCode})</span> : null}
                </button>
              ))}
            </div>
          </div>
        ))}
        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
          <Select aria-label="Dimension" className="h-8 w-44" value={dim} onChange={(e) => setDim(e.target.value)}>
            <option value="">Dimension…</option>
            {(tax.data ?? []).map((d) => <option key={d.key} value={d.key}>{d.label}</option>)}
          </Select>
          <Input aria-label="New value" placeholder="New value" className="h-8 w-48" value={value} onChange={(e) => setValue(e.target.value)} />
          <Select aria-label="Value domain" className="h-8 w-36" value={domain} onChange={(e) => setDomain(e.target.value)}>
            <option value="">All domains</option>
            {(me?.domains ?? []).map((d) => <option key={d.code} value={d.code}>{d.code} only</option>)}
          </Select>
          <Button size="sm" icon={<Plus className="h-4 w-4" />} disabled={!dim || !value.trim()} loading={act.isPending}
            onClick={() => act.mutate({ kind: 'add', key: dim, value: value.trim(), domain: domain || null }, { onSuccess: () => setValue(''), onError })}>
            Add value
          </Button>
        </div>
      </CardBody>
    </Card>
  )
}

function DomainGuideline({ code }: { code: string }) {
  const toast = useToast()
  const g = useDomainGuideline(code)
  const save = useSaveDomainGuideline(code)
  const [text, setText] = useState('')
  useEffect(() => setText(g.data?.text ?? ''), [g.data?.text])
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 text-sm font-medium">{code} <Badge tone="neutral">v{g.data?.version ?? 0}</Badge></div>
      <textarea aria-label={`Default response guidelines for ${code}`} rows={4} maxLength={2000} value={text} disabled={!g.data?.canEdit}
        onChange={(e) => setText(e.target.value)} className="block w-full rounded-md border border-border px-3 py-2 text-sm" />
      <div className="flex items-center justify-between text-xs text-muted">
        <span>{text.length} / 2000</span>
        {g.data?.canEdit && <Button size="sm" variant="secondary" loading={save.isPending} onClick={() => save.mutate(text, { onSuccess: () => toast.success(`${code} default saved.`), onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Failed.') })}>Save</Button>}
      </div>
    </div>
  )
}

/** Default response guidelines per business domain (copied into new RFPs of that domain only). */
export function DomainGuidelinesCard() {
  const { me } = useAuth()
  return (
    <Card>
      <CardHeader title="Default response guidelines" description="Copied into the RFP Settings of new RFPs of each domain. Existing RFPs are not changed." />
      <CardBody className="grid gap-4 md:grid-cols-2">
        {(me?.domains ?? []).map((d) => <DomainGuideline key={d.code} code={d.code} />)}
      </CardBody>
    </Card>
  )
}

/** Settings > Tag Vocabulary (Emplay M20). */
export function TagVocabularyPage() {
  return (
    <>
      <PageHeader title="Tag Vocabulary" description="Dimensions and values used to tag Content Library items. AI tagging may only pick these values." />
      <TagVocabularyCard />
    </>
  )
}
