import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'

import type { ComplianceVocabulary } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, CardHeader } from '@/components/ui/Card'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { ErrorState, errorMessage } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { useVocabularies, useVocabularyMutation } from '@/pages/rfps/compliance.api'

const CANONICAL: [string, string][] = [
  ['comply', 'Comply'],
  ['comply_with_clarification', 'Comply with clarification / Noted'],
  ['enhancement', 'Enhancement'],
  ['alternative', 'Alternative'],
  ['deviation', 'Deviation / Variation'],
  ['exception', 'Exception / Excluded'],
  ['option', 'Option'],
  ['not_applicable', 'Not applicable'],
  ['manual_check', 'Requires manual check'],
]

/** Tenant Settings: compliance vocabularies (house codes per domain, customer formats), each code mapped to an
 * internal status so statements can be exported in any vocabulary (BR-060). */
export function ComplianceVocabulariesCard() {
  const toast = useToast()
  const list = useVocabularies(true)
  const save = useVocabularyMutation()
  const [editing, setEditing] = useState<ComplianceVocabulary | 'new' | null>(null)
  return (
    <Card>
      <CardHeader
        title="Compliance vocabularies"
        description="Codes used in tables of compliance. Each code maps to an internal status, so the matrix can be exported in the customer's format."
        actions={<Button size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => setEditing('new')}>Add vocabulary</Button>}
      />
      <CardBody>
        {list.isPending ? <Spinner className="text-brand" /> : list.isError ? <ErrorState error={list.error} /> : (
          <ul className="divide-y divide-border" aria-label="Compliance vocabularies">
            {list.data.map((v) => (
              <li key={v.id} className={`flex flex-wrap items-center justify-between gap-2 py-2 ${v.isActive ? '' : 'opacity-60'}`}>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5 font-medium">
                    {v.name}
                    <Badge>{v.domainCode ?? 'All domains'}</Badge>
                    {v.isDefault && <Badge tone="success">Default</Badge>}
                    {v.isSystem && <Badge tone="info">House</Badge>}
                    {!v.isActive && <Badge>Inactive</Badge>}
                  </div>
                  <div className="text-xs text-muted">{v.codes.map((c) => `${c.code} = ${c.label}`).join(' · ')}</div>
                </div>
                <div className="flex gap-1">
                  {v.isActive && !v.isDefault && v.domainCode && (
                    <Button size="sm" variant="ghost" onClick={() => save.mutate({ id: v.id, patch: { isDefault: true } }, { onSuccess: () => toast.success('Default changed.'), onError: (e) => toast.error(errorMessage(e)) })}>Make default</Button>
                  )}
                  <Button size="sm" variant="secondary" onClick={() => setEditing(v)}>Edit</Button>
                  <Button size="sm" variant="ghost" onClick={() => save.mutate({ id: v.id, patch: { isActive: !v.isActive } }, { onError: (e) => toast.error(errorMessage(e)) })}>
                    {v.isActive ? 'Deactivate' : 'Activate'}
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardBody>
      {editing && <VocabularyModal v={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
    </Card>
  )
}

function VocabularyModal({ v, onClose }: { v: ComplianceVocabulary | null; onClose: () => void }) {
  const toast = useToast()
  const { me } = useAuth()
  const save = useVocabularyMutation()
  const [name, setName] = useState(v?.name ?? '')
  const [domain, setDomain] = useState(v?.domainCode ?? me?.domains[0]?.code ?? '')
  const [codes, setCodes] = useState(v?.codes.map((c) => ({ ...c })) ?? [{ code: '', label: '', canonical: 'comply' }])
  const set = (i: number, patch: Partial<(typeof codes)[number]>) => setCodes(codes.map((c, j) => (j === i ? { ...c, ...patch } : c)))
  const valid = name.trim() && codes.length > 0 && codes.every((c) => c.code.trim())
  const submit = () => {
    const clean = codes.map((c) => ({ code: c.code.trim(), label: c.label.trim() || c.code.trim(), canonical: c.canonical }))
    save.mutate(
      v ? { id: v.id, patch: { name: name.trim(), codes: clean } } : { create: { name: name.trim(), domain: domain || null, codes: clean, isDefault: false } },
      { onSuccess: () => { toast.success('Vocabulary saved.'); onClose() }, onError: (e) => toast.error(errorMessage(e)) },
    )
  }
  return (
    <Modal open size="lg" onOpenChange={(o) => !o && onClose()} title={v ? `Edit ${v.name}` : 'Add compliance vocabulary'}
      description="Codes already used on RFPs cannot be removed; deactivate the vocabulary instead."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!valid} loading={save.isPending} onClick={submit}>Save</Button></>}>
      <div className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Name" required>{(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />}</Field>
          <Field label="Business domain">
            {(id) => (
              <Select id={id} value={domain} disabled={!!v} onChange={(e) => setDomain(e.target.value)}>
                <option value="">All domains</option>
                {(me?.domains ?? []).map((d) => <option key={d.code} value={d.code}>{d.code}</option>)}
              </Select>
            )}
          </Field>
        </div>
        <table className="w-full text-sm" aria-label="Codes">
          <thead className="text-left text-xs tracking-wide text-slate-600 uppercase">
            <tr><th className="py-1">Code</th><th className="py-1">Label</th><th className="py-1">Internal status</th><th /></tr>
          </thead>
          <tbody>
            {codes.map((c, i) => (
              <tr key={i}>
                <td className="py-1 pr-2"><Input aria-label={`Code ${i + 1}`} className="h-8 w-24" value={c.code} maxLength={16} onChange={(e) => set(i, { code: e.target.value })} /></td>
                <td className="py-1 pr-2"><Input aria-label={`Label ${i + 1}`} className="h-8" value={c.label} maxLength={80} onChange={(e) => set(i, { label: e.target.value })} /></td>
                <td className="py-1 pr-2">
                  <Select aria-label={`Internal status ${i + 1}`} className="h-8" value={c.canonical} onChange={(e) => set(i, { canonical: e.target.value })}>
                    {CANONICAL.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </Select>
                </td>
                <td className="py-1"><Button size="sm" variant="ghost" icon={<Trash2 className="h-4 w-4" />} aria-label={`Remove code ${i + 1}`} disabled={codes.length === 1} onClick={() => setCodes(codes.filter((_, j) => j !== i))} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        <Button size="sm" variant="secondary" icon={<Plus className="h-4 w-4" />} onClick={() => setCodes([...codes, { code: '', label: '', canonical: 'comply' }])}>Add code</Button>
      </div>
    </Modal>
  )
}
