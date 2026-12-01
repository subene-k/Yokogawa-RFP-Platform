import { ChevronLeft, ChevronRight, FileSearch } from 'lucide-react'
import { createContext, useContext, useState, type ReactNode } from 'react'

import type { Citation } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { Spinner } from '@/components/ui/Spinner'
import { ErrorState } from '@/components/ui/States'
import { usePage } from '@/pages/rfps/summary.api'

interface SourceTarget {
  fileId: string
  filename: string
  page: number
}

const SourceContext = createContext<((t: SourceTarget) => void) | null>(null)

/** Provides the "view source page" dialog for every citation chip inside it. */
export function SourceViewerProvider({ rfpId, children }: { rfpId: string; children: ReactNode }) {
  const [target, setTarget] = useState<SourceTarget | null>(null)
  return (
    <SourceContext.Provider value={setTarget}>
      {children}
      {target && <SourceModal rfpId={rfpId} target={target} onClose={() => setTarget(null)} onPage={(page) => setTarget({ ...target, page })} />}
    </SourceContext.Provider>
  )
}

function SourceModal({ rfpId, target, onClose, onPage }: { rfpId: string; target: SourceTarget; onClose: () => void; onPage: (p: number) => void }) {
  const page = usePage(rfpId, target.fileId, target.page)
  const count = page.data?.pageCount ?? 0
  return (
    <Modal
      open
      size="lg"
      onOpenChange={(o) => !o && onClose()}
      title={`${target.filename} — page ${target.page}${count ? ` of ${count}` : ''}`}
      description="Extracted text of the cited page. Use it to check the AI statement against the tender."
      footer={
        <div className="flex w-full items-center justify-between">
          <div className="flex gap-1">
            <Button variant="secondary" size="sm" aria-label="Previous page" disabled={target.page <= 1} onClick={() => onPage(target.page - 1)}>
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <Button variant="secondary" size="sm" aria-label="Next page" disabled={!count || target.page >= count} onClick={() => onPage(target.page + 1)}>
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
        </div>
      }
    >
      {page.isPending ? (
        <div className="py-10 text-center"><Spinner className="text-brand" /></div>
      ) : page.isError ? (
        <ErrorState error={page.error} />
      ) : (
        <>
          {page.data.label && <div className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">{page.data.label}</div>}
          {page.data.source !== 'text' && <p className="mb-2 text-xs text-amber-700">Text recognised by OCR from a scanned page — check against the original.</p>}
          <pre className="max-h-[55vh] overflow-auto rounded-md bg-slate-50 p-3 font-sans text-sm whitespace-pre-wrap text-ink">
            {page.data.text || '(No text on this page.)'}
          </pre>
        </>
      )}
    </Modal>
  )
}

/** Small "F1 p.3" chips that open the cited page. Renders nothing when there are no citations. */
export function CitationChips({ citations }: { citations: Citation[] }) {
  const open = useContext(SourceContext)
  if (!citations.length) return null
  return (
    <span className="ml-1 inline-flex flex-wrap gap-1 align-middle">
      {citations.map((c) => (
        <button
          key={`${c.fileId}-${c.page}`}
          type="button"
          title={`${c.filename}, page ${c.page}`}
          aria-label={`Source: ${c.filename}, page ${c.page}`}
          onClick={() => open?.({ fileId: c.fileId, filename: c.filename, page: c.page })}
          className="inline-flex items-center gap-0.5 rounded border border-cyan-200 bg-cyan-50 px-1.5 text-[10px] font-semibold text-cyan-900 hover:bg-cyan-100"
        >
          <FileSearch className="h-3 w-3" aria-hidden />
          {c.label} p.{c.page}
        </button>
      ))}
    </span>
  )
}
