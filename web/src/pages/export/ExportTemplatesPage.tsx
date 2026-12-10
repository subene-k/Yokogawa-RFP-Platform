import * as Tabs from '@radix-ui/react-tabs'
import { ArrowRight, FileStack, Upload } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'

import type { ExportTemplate, OutlineItem, TemplateManifest, TemplateManifestIn } from '@/api/types'
import { useAuth } from '@/auth/AuthProvider'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardBody, PageHeader } from '@/components/ui/Card'
import { Field, Input, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState, InlineError, errorMessage } from '@/components/ui/States'
import { useToast } from '@/components/ui/Toast'
import { formatDateTime } from '@/lib/cn'
import { useProposalTypes } from '@/pages/rfps/rfps.api'
import {
  FILL_MODE_LABEL,
  TEMPLATE_STATUS,
  downloadFile,
  useManifest,
  useSaveManifest,
  useTemplateAction,
  useTemplatePreview,
  useTemplateVersions,
  useTemplates,
  useUploadTemplate,
  useUploadVersion,
} from './export.api'

const textarea =
  'block w-full rounded-md border border-border bg-white px-3 py-2 text-sm text-ink shadow-sm focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/30'

const kb = (n: number) => (n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`)

/** Settings → Export Templates (Emplay parity + domain, proposal types, versions, default per domain). */
export function ExportTemplatesPage() {
  const [archived, setArchived] = useState(false)
  const list = useTemplates(archived)
  const [uploading, setUploading] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  return (
    <>
      <PageHeader
        title="Export Templates"
        description="Word masters your proposals are rendered into. Each template belongs to one business domain (or is shared) and must be reviewed and accepted before it can be used."
        actions={<Button icon={<Upload className="h-4 w-4" />} onClick={() => setUploading(true)}>Upload template</Button>}
      />
      <Card>
        <CardBody>
          <label className="mb-3 flex items-center gap-2 text-sm text-muted">
            <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Show archived templates
          </label>
          {list.isPending ? (
            <Spinner className="text-brand" />
          ) : list.isError ? (
            <ErrorState error={list.error} onRetry={() => void list.refetch()} />
          ) : list.data.length === 0 ? (
            <EmptyState
              icon={<FileStack className="h-10 w-10" aria-hidden />}
              title="No export templates yet"
              description="Upload a Word master (.docx) with chapter headings, placeholders such as <<Customer>> and instructions to the author."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm" aria-label="Export templates">
                <thead className="text-left text-xs tracking-wide text-muted uppercase">
                  <tr>
                    <th className="py-2 pr-3">Template</th>
                    <th className="py-2 pr-3">Domain</th>
                    <th className="py-2 pr-3">Format</th>
                    <th className="py-2 pr-3">Archetype</th>
                    <th className="py-2 pr-3">Chapters</th>
                    <th className="py-2 pr-3">Version</th>
                    <th className="py-2 pr-3">Default</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {list.data.map((t) => (
                    <tr key={t.id} className={t.archivedAt ? 'opacity-60' : ''}>
                      <td className="py-2 pr-3">
                        <div className="font-medium text-ink">{t.name}</div>
                        <div className="text-xs text-muted">{t.filename} · {kb(t.sizeBytes)}</div>
                      </td>
                      <td className="py-2 pr-3">
                        <div className="flex flex-wrap gap-1">
                          <Badge>{t.domain.code}</Badge>
                          {t.isShared && <Badge tone="info">Shared</Badge>}
                          {t.proposalTypeCodes.map((c) => <Badge key={c} tone="brand">{c}</Badge>)}
                        </div>
                      </td>
                      <td className="py-2 pr-3">DOCX</td>
                      <td className="py-2 pr-3">{t.archetype}</td>
                      <td className="py-2 pr-3">{t.sections}</td>
                      <td className="py-2 pr-3">v{t.versionNo}{t.isActive ? '' : ' (inactive)'}</td>
                      <td className="py-2 pr-3">{t.isDefault ? <Badge tone="success">Default</Badge> : '—'}</td>
                      <td className="py-2 pr-3"><Badge tone={TEMPLATE_STATUS[t.status]?.tone ?? 'neutral'}>{TEMPLATE_STATUS[t.status]?.label ?? t.status}</Badge></td>
                      <td className="py-2 text-right">
                        <Button size="sm" variant="ghost" onClick={() => setOpen(t.id)} aria-label={`Review manifest of ${t.name}`}>
                          Review manifest <ArrowRight className="h-4 w-4" aria-hidden />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardBody>
      </Card>
      {uploading && <UploadTemplateModal onClose={() => setUploading(false)} onUploaded={(id) => { setUploading(false); setOpen(id) }} />}
      {open && <ManifestModal templateId={open} onClose={() => setOpen(null)} onSwitch={setOpen} />}
    </>
  )
}

function UploadTemplateModal({ onClose, onUploaded }: { onClose: () => void; onUploaded: (id: string) => void }) {
  const { me, can } = useAuth()
  const toast = useToast()
  const upload = useUploadTemplate()
  const types = useProposalTypes()
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState('')
  const [domain, setDomain] = useState(me?.domains[0]?.code ?? '')
  const [codes, setCodes] = useState<string[]>([])
  const [shared, setShared] = useState(false)
  const [depth, setDepth] = useState(1)
  const [error, setError] = useState<string | null>(null)
  const domainTypes = (types.data ?? []).filter((t) => t.domainCode === domain && t.isActive)
  const submit = () => {
    if (!file) return setError('Choose a .docx file.')
    setError(null)
    upload.mutate(
      { file, name: name.trim() || file.name.replace(/\.docx$/i, ''), businessDomain: domain, proposalTypeCodes: codes, isShared: shared, depth },
      {
        onSuccess: (t) => {
          toast.success('Template analysed. Review the manifest and accept it.')
          onUploaded(t.id)
        },
        onError: (e) => setError(errorMessage(e)),
      },
    )
  }
  return (
    <Modal
      open
      onOpenChange={(o) => !o && onClose()}
      title="Upload export template"
      description="A branded Word document (.docx) with chapter headings, placeholders and instructions. Macro-enabled files are refused."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={upload.isPending} onClick={submit}>Upload and analyse</Button></>}
    >
      <div className="space-y-4">
        <Field label="Word file" required>
          {(id) => <input id={id} type="file" accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />}
        </Field>
        <Field label="Name" hint="Defaults to the file name.">
          {(id) => <Input id={id} value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />}
        </Field>
        <Field label="Business domain" required>
          {(id) => (
            <Select id={id} value={domain} onChange={(e) => { setDomain(e.target.value); setCodes([]) }}>
              {(me?.domains ?? []).map((d) => <option key={d.code} value={d.code}>{d.name}</option>)}
            </Select>
          )}
        </Field>
        <fieldset>
          <legend className="text-xs font-semibold tracking-wide text-slate-600 uppercase">Proposal types</legend>
          <div className="mt-1.5 flex flex-wrap gap-3 text-sm">
            {domainTypes.map((t) => (
              <label key={t.code} className="flex items-center gap-1.5">
                <input type="checkbox" checked={codes.includes(t.code)} onChange={(e) => setCodes(e.target.checked ? [...codes, t.code] : codes.filter((c) => c !== t.code))} />
                {t.name}
              </label>
            ))}
            {domainTypes.length === 0 && <span className="text-muted">None for this domain.</span>}
          </div>
        </fieldset>
        <Field label="Chapter depth" hint="Use 2 for proposals whose content sits in sub-chapters (e.g. Scope of Supply > Hardware), as in the TLS and AMB proposals.">
          {(id) => (
            <Select id={id} value={depth} onChange={(e) => setDepth(Number(e.target.value))}>
              <option value={1}>1 — chapters</option>
              <option value={2}>2 — chapters and sub-chapters</option>
              <option value={3}>3 — down to sections</option>
            </Select>
          )}
        </Field>
        {can('share_library_content') && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={shared} onChange={(e) => setShared(e.target.checked)} /> Shared between RSBM and DES
          </label>
        )}
        <InlineError message={error} />
      </div>
    </Modal>
  )
}

type Draft = {
  sections: Record<string, { guidance: string; fillMode: string; isOptional: boolean; isExcluded: boolean; requirementTypes: string[] }>
  placeholders: Record<string, { binding: string; constantValue: string }>
  strip: Record<string, boolean>
  settings: TemplateManifest['settings']
}

function draftOf(m: TemplateManifest): Draft {
  return {
    sections: Object.fromEntries(m.sections.map((s) => [s.id, { guidance: s.guidance, fillMode: s.fillMode, isOptional: s.isOptional, isExcluded: s.isExcluded, requirementTypes: s.requirementTypes }])),
    placeholders: Object.fromEntries(m.placeholders.map((p) => [p.id, { binding: p.binding, constantValue: p.constantValue ?? '' }])),
    strip: Object.fromEntries(m.boilerplate.map((b) => [b.text, b.strip ?? true])),
    settings: m.settings,
  }
}

function ManifestModal({ templateId, onClose, onSwitch }: { templateId: string; onClose: () => void; onSwitch: (id: string) => void }) {
  const toast = useToast()
  const manifest = useManifest(templateId)
  const save = useSaveManifest(templateId)
  const action = useTemplateAction(templateId)
  const newVersion = useUploadVersion(templateId)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [dirty, setDirty] = useState(false)
  const [tab, setTab] = useState('chapters')
  const [error, setError] = useState<string | null>(null)
  const m = manifest.data
  useEffect(() => {
    if (m && !dirty) setDraft(draftOf(m))
  }, [m, dirty])

  const body = (accept: boolean): TemplateManifestIn | null => {
    if (!m || !draft) return null
    return {
      version: m.template.version,
      accept,
      sections: m.sections.map((s) => ({ id: s.id, ...draft.sections[s.id]! })) as TemplateManifestIn['sections'],
      placeholders: m.placeholders.map((p) => ({
        id: p.id,
        binding: draft.placeholders[p.id]!.binding,
        constantValue: draft.placeholders[p.id]!.binding === 'constant' ? draft.placeholders[p.id]!.constantValue : null,
      })) as TemplateManifestIn['placeholders'],
      boilerplate: m.boilerplate.map((b) => ({ text: b.text, reason: b.reason ?? '', strip: draft.strip[b.text] ?? true })),
      settings: draft.settings,
    }
  }
  const submit = (accept: boolean) => {
    const b = body(accept)
    if (!b) return
    setError(null)
    save.mutate(b, {
      onSuccess: () => {
        setDirty(false)
        toast.success(accept ? 'Manifest accepted: the template can be used for exports.' : 'Manifest saved.')
      },
      onError: (e) => setError(errorMessage(e)),
    })
  }
  const act = (a: Parameters<typeof action.mutate>[0], ok: string) =>
    action.mutate(a, { onSuccess: () => { setDirty(false); toast.success(ok) }, onError: (e) => toast.error(errorMessage(e)) })

  const t = m?.template
  const editable = !!t?.canManage && !t.archivedAt
  return (
    <Modal
      open
      size="xl"
      onOpenChange={(o) => !o && onClose()}
      title={t ? `${t.name} — v${t.versionNo}` : 'Template manifest'}
      description="Chapters in render order, how each is filled, placeholders and the instructions removed from every export."
      footer={
        editable && t ? (
          <div className="flex w-full flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="ghost" loading={action.isPending} onClick={() => act({ kind: 'reanalyse' }, 'Analysed again; your edits were kept.')}>Re-analyse (keeps edits)</Button>
              <Button size="sm" variant="ghost" onClick={() => act({ kind: 'suggest-guidance' }, 'AI guidance requested for chapters you have not edited.')}>Suggest guidance (AI)</Button>
              {t.status === 'ready' && !t.isActive && <Button size="sm" variant="secondary" onClick={() => act({ kind: 'activate' }, 'This version is now active.')}>Activate this version</Button>}
              {t.status === 'ready' && t.isActive && <Button size="sm" variant="secondary" onClick={() => act({ kind: 'default', value: !t.isDefault }, t.isDefault ? 'No longer the default.' : `Default for ${t.domain.code}.`)}>{t.isDefault ? 'Remove default' : `Make default for ${t.domain.code}`}</Button>}
              <label className="inline-flex cursor-pointer items-center rounded-md px-3 text-sm hover:bg-slate-100">
                {newVersion.isPending ? <Spinner size="sm" /> : 'Upload new version'}
                <input type="file" className="sr-only" accept=".docx" onChange={(e) => {
                  const f = e.target.files?.[0]
                  if (f) newVersion.mutate(f, { onSuccess: (v) => { toast.success(`Version ${v.versionNo} uploaded; review and accept it.`); onSwitch(v.id) }, onError: (er) => toast.error(errorMessage(er)) })
                }} />
              </label>
              <Button size="sm" variant="ghost" onClick={() => act({ kind: 'archive', value: true }, 'Template archived.')}>Archive</Button>
            </div>
            <div className="flex gap-2">
              <Button variant="secondary" onClick={onClose}>Discard</Button>
              <Button variant="secondary" loading={save.isPending} disabled={!dirty} onClick={() => submit(false)}>Save</Button>
              <Button loading={save.isPending} onClick={() => submit(true)}>Save &amp; Accept</Button>
            </div>
          </div>
        ) : t?.archivedAt && t.canManage ? (
          <Button onClick={() => act({ kind: 'archive', value: false }, 'Template restored.')}>Restore</Button>
        ) : undefined
      }
    >
      {manifest.isPending || !draft || !m ? (
        <Spinner className="text-brand" />
      ) : manifest.isError ? (
        <ErrorState error={manifest.error} />
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone={TEMPLATE_STATUS[m.template.status]?.tone ?? 'neutral'}>{TEMPLATE_STATUS[m.template.status]?.label}</Badge>
            <Badge>{m.template.domain.code}</Badge>
            {m.template.isShared && <Badge tone="info">Shared</Badge>}
            {m.template.isActive && <Badge tone="success">Active</Badge>}
            {m.template.isDefault && <Badge tone="success">Default</Badge>}
            <span className="text-muted">Archetype {m.template.archetype} · hash {m.template.sha256.slice(0, 10)}…</span>
            <Button size="sm" variant="ghost" onClick={() => void downloadFile(`/export-templates/${m.template.id}/download`, m.template.filename).catch((e) => toast.error(errorMessage(e)))}>Download .docx</Button>
          </div>
          {m.template.warnings.length > 0 && (
            <ul className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" aria-label="Template warnings">
              {m.template.warnings.map((w) => <li key={w}>{w}</li>)}
            </ul>
          )}
          <Tabs.Root value={tab} onValueChange={setTab}>
            <Tabs.List aria-label="Manifest" className="mb-3 flex gap-1 border-b border-border text-sm">
              {[['chapters', `Chapters (${m.sections.length})`], ['placeholders', `Placeholders (${m.placeholders.length})`], ['strip', `Instructions to strip (${m.boilerplate.length})`], ['settings', 'Response chapter'], ['versions', 'Versions'], ['preview', 'Preview']].map(([k, l]) => (
                <Tabs.Trigger key={k} value={k!} className="-mb-px border-b-2 border-transparent px-3 py-2 text-muted data-[state=active]:border-brand data-[state=active]:text-primary">{l}</Tabs.Trigger>
              ))}
            </Tabs.List>
            <Tabs.Content value="chapters">
              <ol className="space-y-3" aria-label="Template chapters">
                {m.sections.map((s) => {
                  const d = draft.sections[s.id]!
                  const set = (patch: Partial<typeof d>) => { setDraft({ ...draft, sections: { ...draft.sections, [s.id]: { ...d, ...patch } } }); setDirty(true) }
                  return (
                    <li key={s.id} className={`rounded-md border border-border p-3 ${d.isExcluded ? 'opacity-60' : ''}`}>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="font-medium text-ink" style={{ paddingLeft: `${(s.headingLevel - (m.sections[0]?.headingLevel ?? 1)) * 16}px` }}>{s.ordinal}. {s.headingText} <span className="text-xs font-normal text-muted">({s.styleName ?? 'heading'}{s.subheadings.length ? ` · ${s.subheadings.length} sub-headings` : ''} · {s.bodyChars} characters)</span></div>
                        <div className="flex flex-wrap items-center gap-3 text-sm">
                          <Select aria-label={`Fill mode for ${s.headingText}`} value={d.fillMode} disabled={!editable} onChange={(e) => set({ fillMode: e.target.value })} className="h-8 w-56">
                            {Object.entries(FILL_MODE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                          </Select>
                          <label className="flex items-center gap-1"><input type="checkbox" checked={d.isOptional} disabled={!editable} onChange={(e) => set({ isOptional: e.target.checked })} /> Optional</label>
                          <label className="flex items-center gap-1"><input type="checkbox" checked={d.isExcluded} disabled={!editable} onChange={(e) => set({ isExcluded: e.target.checked })} /> Exclude</label>
                        </div>
                      </div>
                      <div className="mt-2 grid gap-2 md:grid-cols-[1fr_14rem]">
                        <div>
                          <div className="mb-1 text-xs text-muted">Guidance · {s.guidanceSource === 'ai' ? 'AI suggestion' : s.guidanceSource === 'human' ? 'edited' : 'inferred from title'}</div>
                          <textarea aria-label={`Guidance for ${s.headingText}`} rows={2} maxLength={2000} className={textarea} value={d.guidance} disabled={!editable} onChange={(e) => set({ guidance: e.target.value })} />
                        </div>
                        {d.fillMode === 'synthesise' && (
                          <div>
                            <div className="mb-1 text-xs text-muted">Use answers of these requirement types (none = all)</div>
                            <select multiple aria-label={`Requirement types for ${s.headingText}`} size={4} className={textarea} value={d.requirementTypes} disabled={!editable}
                              onChange={(e) => set({ requirementTypes: Array.from(e.target.selectedOptions).map((o) => o.value) })}>
                              {m.requirementTypes.map((rt) => <option key={rt} value={rt}>{rt}</option>)}
                            </select>
                          </div>
                        )}
                      </div>
                    </li>
                  )
                })}
              </ol>
            </Tabs.Content>
            <Tabs.Content value="placeholders">
              {m.placeholders.length === 0 ? <p className="text-sm text-muted">No placeholders found (use &lt;&lt;Customer&gt;&gt;, {'{{customer}}'} or tagged content controls).</p> : (
                <table className="w-full text-sm" aria-label="Placeholders">
                  <thead className="text-left text-xs text-muted uppercase"><tr><th className="py-1">Placeholder</th><th>Found</th><th>Filled with</th><th>Fixed text</th></tr></thead>
                  <tbody className="divide-y divide-border">
                    {m.placeholders.map((p) => {
                      const d = draft.placeholders[p.id]!
                      const set = (patch: Partial<typeof d>) => { setDraft({ ...draft, placeholders: { ...draft.placeholders, [p.id]: { ...d, ...patch } } }); setDirty(true) }
                      return (
                        <tr key={p.id}>
                          <td className="py-1.5 font-mono text-xs">{p.token}</td>
                          <td>{p.occurrences}×</td>
                          <td><Select aria-label={`Binding for ${p.token}`} className="h-8" value={d.binding} disabled={!editable} onChange={(e) => set({ binding: e.target.value })}>
                            {Object.entries(m.bindings).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                          </Select></td>
                          <td>{d.binding === 'constant' && <Input aria-label={`Fixed text for ${p.token}`} className="h-8" value={d.constantValue} maxLength={500} disabled={!editable} onChange={(e) => set({ constantValue: e.target.value })} />}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              )}
            </Tabs.Content>
            <Tabs.Content value="strip">
              {m.boilerplate.length === 0 ? <p className="text-sm text-muted">No instructions to the author were found.</p> : (
                <ul className="space-y-1.5 text-sm" aria-label="Instructions to strip">
                  {m.boilerplate.map((b) => (
                    <li key={b.text}><label className="flex items-start gap-2">
                      <input type="checkbox" className="mt-1" checked={draft.strip[b.text] ?? true} disabled={!editable} onChange={(e) => { setDraft({ ...draft, strip: { ...draft.strip, [b.text]: e.target.checked } }); setDirty(true) }} />
                      <span>{b.text} <span className="text-xs text-muted">· {b.reason}</span></span>
                    </label></li>
                  ))}
                </ul>
              )}
            </Tabs.Content>
            <Tabs.Content value="settings">
              <div className="grid gap-3 md:grid-cols-2">
                <Field label="Chapter depth (saving re-analyses, keeping edits)">
                  {(id) => (
                    <Select id={id} value={draft.settings.depth ?? 1} disabled={!editable} onChange={(e) => { setDraft({ ...draft, settings: { ...draft.settings, depth: Number(e.target.value) } }); setDirty(true) }}>
                      <option value={1}>1 — chapters</option>
                      <option value={2}>2 — chapters and sub-chapters</option>
                      <option value={3}>3 — down to sections</option>
                    </Select>
                  )}
                </Field>
                <Field label="Chapter title (when appended at the end)">
                  {(id) => <Input id={id} value={draft.settings.chapterTitle ?? ''} maxLength={200} disabled={!editable} onChange={(e) => { setDraft({ ...draft, settings: { ...draft.settings, chapterTitle: e.target.value } }); setDirty(true) }} />}
                </Field>
                <div className="space-y-2 pt-5 text-sm">
                  {([['includeResponses', 'Add the requirement-by-requirement response chapter'], ['includeRequirementText', 'Quote the requirement text above each answer'],['includeCompliance', 'Add compliance statements and a summary table'], ['updateToc', 'Ask Word to refresh the table of contents on opening']] as const).map(([k, l]) => (
                    <label key={k} className="flex items-center gap-2"><input type="checkbox" checked={!!draft.settings[k]} disabled={!editable} onChange={(e) => { setDraft({ ...draft, settings: { ...draft.settings, [k]: e.target.checked } }); setDirty(true) }} /> {l}</label>
                  ))}
                </div>
              </div>
              <p className="mt-3 text-xs text-muted">The response chapter goes under the chapter marked "Requirement responses go here"; without one it is appended at the end with the title above. Untick "Add the requirement-by-requirement response chapter" for narrative proposals: the approved answers then only feed the chapters written from answers.</p>
            </Tabs.Content>
            <Tabs.Content value="versions"><Versions templateId={templateId} onSwitch={onSwitch} /></Tabs.Content>
            <Tabs.Content value="preview"><TemplatePreview templateId={templateId} /></Tabs.Content>
          </Tabs.Root>
          <InlineError message={error} />
        </div>
      )}
    </Modal>
  )
}

function Versions({ templateId, onSwitch }: { templateId: string; onSwitch: (id: string) => void }) {
  const v = useTemplateVersions(templateId)
  if (v.isPending) return <Spinner className="text-brand" />
  if (v.isError) return <ErrorState error={v.error} />
  return (
    <ul className="divide-y divide-border text-sm" aria-label="Template versions">
      {v.data.map((x: ExportTemplate) => (
        <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
          <span>v{x.versionNo} · {x.filename} · uploaded {formatDateTime(x.createdAt)}{x.createdBy ? ` by ${x.createdBy.displayName}` : ''}{x.acceptedBy ? ` · accepted by ${x.acceptedBy.displayName}` : ''}</span>
          <span className="flex items-center gap-2">
            <Badge tone={TEMPLATE_STATUS[x.status]?.tone ?? 'neutral'}>{TEMPLATE_STATUS[x.status]?.label}</Badge>
            {x.isActive && <Badge tone="success">Active</Badge>}
            {x.id !== templateId && <Button size="sm" variant="ghost" onClick={() => onSwitch(x.id)}>Open</Button>}
          </span>
        </li>
      ))}
    </ul>
  )
}

export function OutlineView({ items }: { items: OutlineItem[] }) {
  const shown = useMemo(() => items.slice(0, 400), [items])
  return (
    <div className="max-h-[55vh] space-y-1.5 overflow-y-auto rounded-md border border-border bg-slate-50 p-4 text-sm" aria-label="Document preview">
      {shown.map((i, k) =>
        i.type === 'heading' ? (
          <div key={k} className={`font-semibold text-ink ${i.level === 1 ? 'mt-3 text-base' : ''}`} style={{ paddingLeft: `${((i.level ?? 1) - 1) * 12}px` }}>{i.text}</div>
        ) : i.type === 'table' ? (
          <table key={k} className="my-1 w-full border border-border bg-white text-xs"><tbody>
            {(i.rows ?? []).map((r, ri) => <tr key={ri}>{r.map((c, ci) => <td key={ci} className="border border-border px-1.5 py-0.5">{c}</td>)}</tr>)}
          </tbody></table>
        ) : (
          <p key={k} className="text-slate-700">{i.text}</p>
        ),
      )}
    </div>
  )
}

function TemplatePreview({ templateId }: { templateId: string }) {
  const p = useTemplatePreview(templateId)
  if (p.isPending) return <Spinner className="text-brand" />
  if (p.isError) return <ErrorState error={p.error} />
  return <OutlineView items={p.data} />
}
