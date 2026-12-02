import { Link } from '@tanstack/react-router'
import { BookOpen, ListChecks, MessageSquarePlus, Pencil, Send, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import type { ChatMessage, ChatThread, RfpDetail as Rfp } from '@/api/types'
import { CitationChips, SourceViewerProvider } from '@/components/rfp/Citations'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Spinner } from '@/components/ui/Spinner'
import { EmptyState, ErrorState, errorMessage } from '@/components/ui/States'
import { formatDateTime } from '@/lib/cn'
import { useAsk, useChatInfo, useCreateThread, useDeleteThread, useMessages, useRenameThread, useThreads } from './chat.api'

const QUICK: { tool: string; label: string; question: string }[] = [
  { tool: 'unanswered', label: 'Unanswered requirements', question: 'Which requirements are not answered yet?' },
  { tool: 'mandatory', label: 'Mandatory requirements', question: 'List the mandatory requirements.' },
  { tool: 'gaps', label: 'Gaps & missing evidence', question: 'Show the gaps and missing evidence.' },
  { tool: 'key_dates', label: 'Key dates', question: 'What are the key dates?' },
]

/** Phase 8: chat about one RFP — cited answers from the tender, its requirements and the domain library. */
export function ChatTab({ rfp }: { rfp: Rfp }) {
  const info = useChatInfo()
  const [everyone, setEveryone] = useState(false)
  const threads = useThreads(rfp.id, everyone, info.data?.canChat ?? false)
  const [active, setActive] = useState<string | null>(null)
  const create = useCreateThread(rfp.id)

  const list = threads.data ?? []
  // A deleted (or no longer listed) thread simply stops being the current one.
  const current = list.find((t) => t.id === active) ?? null

  if (info.isPending) return <div className="py-10 text-center"><Spinner className="text-brand" /></div>
  if (info.isError) return <ErrorState error={info.error} />
  if (!info.data.canChat) return <EmptyState title="Chat is not enabled for your role" description="Ask an administrator for the “Chat on RFP” permission." />

  const newChat = () => create.mutate(undefined, { onSuccess: (t) => setActive(t.id) })

  return (
    <SourceViewerProvider rfpId={rfp.id}>
      <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
        <Card className="p-3">
          <Button className="w-full" icon={<MessageSquarePlus className="h-4 w-4" />} onClick={newChat} loading={create.isPending}>New chat</Button>
          {info.data.canViewAll && (
            <label className="mt-3 flex items-center gap-2 text-xs text-muted">
              <input type="checkbox" checked={everyone} onChange={(e) => setEveryone(e.target.checked)} /> Show everyone’s chats (read only)
            </label>
          )}
          <ul className="mt-3 space-y-1" aria-label="Chat threads" role="list">
            {list.map((t) => (
              <li key={t.id}>
                <button type="button" onClick={() => setActive(t.id)} aria-current={t.id === active ? 'true' : undefined}
                  className={`w-full rounded px-2 py-1.5 text-left text-sm ${t.id === active ? 'bg-sky-50 font-medium text-ink' : 'text-slate-700 hover:bg-slate-50'}`}>
                  <div className="truncate">{t.title}</div>
                  <div className="text-[11px] text-muted">{t.mine ? '' : `${t.owner?.displayName ?? 'Someone'} · `}{formatDateTime(t.updatedAt)}</div>
                </button>
              </li>
            ))}
            {threads.isSuccess && !list.length && <li className="px-2 py-4 text-center text-xs text-muted">No chats yet.</li>}
          </ul>
        </Card>
        {current ? (
          <ThreadView key={current.id} rfp={rfp} thread={current} aiEnabled={info.data.aiEnabled} />
        ) : (
          <Card className="p-6">
            <EmptyState
              title="Ask about this RFP"
              description="Answers come only from this tender’s documents and requirements and the approved library of its domain, with sources. Quick actions list unanswered or mandatory requirements, gaps and key dates straight from the data."
              action={<Button icon={<MessageSquarePlus className="h-4 w-4" />} onClick={newChat} loading={create.isPending}>Start a chat</Button>}
            />
          </Card>
        )}
      </div>
    </SourceViewerProvider>
  )
}

function ThreadView({ rfp, thread, aiEnabled }: { rfp: Rfp; thread: ChatThread; aiEnabled: boolean }) {
  const msgs = useMessages(thread.id)
  const ask = useAsk(rfp.id, thread.id)
  const rename = useRenameThread(rfp.id)
  const del = useDeleteThread(rfp.id)
  const [text, setText] = useState('')
  const [pendingQ, setPendingQ] = useState<string | null>(null)
  const bottom = useRef<HTMLDivElement>(null)
  const readOnly = !thread.mine

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: 'end' })
  }, [msgs.data?.length, pendingQ])

  const send = (question: string, tool?: string) => {
    const q = question.trim()
    if (!q || ask.isPending) return
    setPendingQ(q)
    ask.mutate({ question: q, tool }, { onSettled: () => setPendingQ(null), onSuccess: () => setText('') })
  }
  const doRename = () => {
    const title = window.prompt('Rename chat', thread.title)?.trim()
    if (title) rename.mutate({ id: thread.id, title })
  }
  const doDelete = () => {
    if (window.confirm('Delete this chat? It is removed from your list.')) del.mutate(thread.id)
  }

  return (
    <Card className="flex min-h-[60vh] flex-col">
      <div className="flex items-center justify-between border-b border-border px-4 py-2">
        <h2 className="truncate text-sm font-semibold text-ink">{thread.title}</h2>
        {!readOnly && (
          <div className="flex gap-1">
            <Button variant="ghost" size="sm" aria-label="Rename chat" onClick={doRename}><Pencil className="h-4 w-4" /></Button>
            <Button variant="ghost" size="sm" aria-label="Delete chat" onClick={doDelete}><Trash2 className="h-4 w-4" /></Button>
          </div>
        )}
      </div>
      <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4" aria-live="polite" aria-label="Messages">
        {msgs.isPending && <div className="py-6 text-center"><Spinner className="text-brand" /></div>}
        {msgs.isError && <ErrorState error={msgs.error} />}
        {msgs.data?.map((m) => <Message key={m.id} m={m} rfpId={rfp.id} />)}
        {pendingQ && (
          <>
            <div className="ml-auto max-w-[80%] rounded-lg bg-primary px-3 py-2 text-sm whitespace-pre-wrap text-white">{pendingQ}</div>
            <div className="flex items-center gap-2 text-sm text-muted"><Spinner className="h-4 w-4" /> Searching the tender and library…</div>
          </>
        )}
        {ask.isError && <div role="alert" className="text-sm text-danger">{errorMessage(ask.error)}</div>}
        <div ref={bottom} />
      </div>
      {readOnly ? (
        <div className="border-t border-border px-4 py-3 text-xs text-muted">Read only: this chat belongs to {thread.owner?.displayName ?? 'someone else'}.</div>
      ) : (
        <div className="space-y-2 border-t border-border px-4 py-3">
          <div className="flex flex-wrap gap-1.5" aria-label="Quick actions">
            {QUICK.map((q) => (
              <button key={q.tool} type="button" disabled={ask.isPending} onClick={() => send(q.question, q.tool)}
                className="inline-flex items-center gap-1 rounded-full border border-border px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-50">
                <ListChecks className="h-3.5 w-3.5" aria-hidden /> {q.label}
              </button>
            ))}
          </div>
          <div className="flex gap-2">
            <textarea aria-label="Your question" rows={2} value={text} maxLength={4000} onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(text) } }}
              placeholder={aiEnabled ? 'Ask about the tender (Enter to send, Shift+Enter for a new line)' : 'AI is switched off — use the quick actions'}
              className="block w-full rounded-md border border-border px-3 py-2 text-sm" />
            <Button aria-label="Send" icon={<Send className="h-4 w-4" />} onClick={() => send(text)} loading={ask.isPending} disabled={!text.trim()}>Send</Button>
          </div>
        </div>
      )}
    </Card>
  )
}

interface Cite {
  label: string
  kind: 'rfp' | 'requirement' | 'library'
  paragraph: number
  title: string
  fileId?: string
  filename?: string
  page?: number | null
  sectionId?: string
  path?: string
  itemId?: string
  snippet?: string
}

function Message({ m, rfpId }: { m: ChatMessage; rfpId: string }) {
  if (m.role === 'user') {
    return <div className="ml-auto max-w-[80%] rounded-lg bg-primary px-3 py-2 text-sm whitespace-pre-wrap text-white" data-testid="chat-question">{m.content}</div>
  }
  const cites = (m.citations ?? []) as unknown as Cite[]
  const tone = m.status === 'failed' ? 'border-red-200 bg-red-50 text-red-900' : m.status === 'not_found' ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-border bg-white text-ink'
  return (
    <div className={`max-w-[92%] space-y-2 rounded-lg border px-3 py-2 text-sm ${tone}`} data-testid="chat-answer" data-status={m.status}>
      {m.tool ? (
        <ToolAnswer m={m} rfpId={rfpId} />
      ) : m.paragraphs?.length && m.status === 'ok' ? (
        m.paragraphs.map((p, i) => {
          const pc = cites.filter((c) => c.paragraph === i)
          const flagged = (m.unsupported ?? []).includes(i)
          return (
            <p key={i} className={`whitespace-pre-wrap ${flagged ? 'rounded border-l-4 border-amber-400 bg-amber-50 pl-2' : ''}`}>
              {p}
              <CitationChips citations={pc.filter((c) => c.kind === 'rfp').map((c) => ({ fileId: c.fileId!, filename: c.filename ?? c.title, label: c.label, page: c.page ?? 1 }))} />
              {pc.filter((c) => c.kind === 'requirement').map((c) => (
                <Link key={c.label} to="/rfps/$rfpId/sections/$sectionId" params={{ rfpId, sectionId: c.sectionId! }} title={c.title}
                  className="ml-1 inline-flex rounded border border-violet-200 bg-violet-50 px-1.5 align-middle text-[10px] font-semibold text-violet-900 hover:bg-violet-100">
                  {c.label} {c.path}
                </Link>
              ))}
              {pc.filter((c) => c.kind === 'library').map((c) => (
                <span key={c.label} title={`${c.title}${c.page ? `, p.${c.page}` : ''}`}
                  className="ml-1 inline-flex items-center gap-0.5 rounded border border-emerald-200 bg-emerald-50 px-1.5 align-middle text-[10px] font-semibold text-emerald-900">
                  <BookOpen className="h-3 w-3" aria-hidden />{c.label}
                </span>
              ))}
              {flagged && <span className="ml-2 text-[11px] text-amber-800">No sources — verify</span>}
            </p>
          )
        })
      ) : (
        <p className="whitespace-pre-wrap">{m.content}</p>
      )}
      {cites.some((c) => c.kind === 'library') && (
        <details className="text-xs">
          <summary className="cursor-pointer text-primary">Library sources</summary>
          <ul className="mt-1 space-y-1">
            {cites.filter((c) => c.kind === 'library').map((c) => (
              <li key={c.label} className="rounded bg-slate-50 p-2"><span className="font-semibold">[{c.label}] {c.title}{c.page ? `, p.${c.page}` : ''}</span><p className="mt-0.5 line-clamp-3 text-muted">{c.snippet}</p></li>
            ))}
          </ul>
        </details>
      )}
      <div className="text-[11px] text-slate-500">
        {m.tool ? 'From the RFP data · no AI' : m.model ?? ''}{m.droppedCitations ? ` · ${m.droppedCitations} invalid reference(s) removed` : ''} · {formatDateTime(m.createdAt)}
      </div>
    </div>
  )
}

interface ToolRow {
  sectionId?: string
  path?: string
  name?: string
  status?: string
  requiredLevel?: string | null
  answered?: boolean
  reasons?: string[]
  label?: string
  dateText?: string
  citations?: { fileId: string; filename: string; label: string; page: number }[]
}

function ToolAnswer({ m, rfpId }: { m: ChatMessage; rfpId: string }) {
  const rows = (m.items ?? []) as unknown as ToolRow[]
  return (
    <div>
      <p className="font-medium">{m.content}</p>
      {rows.length > 0 && (
        <ul className="mt-2 max-h-80 space-y-1 overflow-auto" aria-label="Results" role="list">
          {rows.map((r, i) => (
            <li key={r.sectionId ?? i} className="rounded bg-slate-50 px-2 py-1">
              {r.sectionId ? (
                <>
                  <Link to="/rfps/$rfpId/sections/$sectionId" params={{ rfpId, sectionId: r.sectionId }} className="font-medium text-primary hover:underline">{r.path} {r.name}</Link>
                  <span className="ml-2 text-xs text-muted">{r.status}{r.answered !== undefined ? (r.answered ? ' · answered' : ' · not answered') : ''}</span>
                  {r.reasons && <div className="text-xs text-amber-800">{r.reasons.join(' · ')}</div>}
                </>
              ) : (
                <span>
                  <span className="font-medium">{r.label}:</span> {r.dateText} <CitationChips citations={r.citations ?? []} />
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
