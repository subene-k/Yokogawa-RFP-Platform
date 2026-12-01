import { FileText, Upload, X } from 'lucide-react'
import { useId, useRef, useState, type DragEvent } from 'react'

import { cn } from '@/lib/cn'
import { ACCEPTED_FILE_TYPES, formatBytes } from '@/lib/rfp'

interface Props {
  files: File[]
  onChange: (files: File[]) => void
  hint?: string
  /** Optional per-file extra controls (e.g. "main document" radio). */
  renderExtra?: (file: File, index: number) => React.ReactNode
  disabled?: boolean
}

/** Accessible multi-file picker with drag and drop. Validation happens on the server (by content, not name). */
export function FileDropzone({ files, onChange, hint, renderExtra, disabled }: Props) {
  const inputId = useId()
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)

  function add(list: FileList | null) {
    if (!list?.length) return
    const next = [...files]
    for (const f of Array.from(list)) {
      if (!next.some((x) => x.name === f.name && x.size === f.size)) next.push(f)
    }
    onChange(next)
  }

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setOver(false)
    if (!disabled) add(e.dataTransfer.files)
  }

  return (
    <div className="space-y-2">
      <label
        htmlFor={inputId}
        onDragOver={(e) => {
          e.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
        className={cn(
          'flex cursor-pointer flex-col items-center justify-center gap-1 rounded-md border-2 border-dashed px-4 py-6 text-center',
          over ? 'border-brand bg-cyan-50' : 'border-border hover:border-brand',
          disabled && 'cursor-not-allowed opacity-60',
        )}
      >
        <Upload className="h-6 w-6 text-primary" aria-hidden />
        <span className="text-sm font-medium text-ink">Click to browse or drag files here</span>
        <span className="text-xs text-muted">{hint ?? 'PDF, Word, Excel, PowerPoint, email (.msg/.eml), ZIP, text'}</span>
        <input
          ref={input}
          id={inputId}
          type="file"
          multiple
          accept={ACCEPTED_FILE_TYPES}
          className="sr-only"
          disabled={disabled}
          onChange={(e) => {
            add(e.target.files)
            if (input.current) input.current.value = ''
          }}
        />
      </label>
      {files.length > 0 && (
        <ul className="divide-y divide-border rounded-md border border-border">
          {files.map((f, i) => (
            <li key={`${f.name}-${f.size}`} className="flex items-center gap-3 px-3 py-2 text-sm">
              <FileText className="h-4 w-4 shrink-0 text-muted" aria-hidden />
              <span className="min-w-0 flex-1 truncate" title={f.name}>
                {f.name}
              </span>
              <span className="shrink-0 text-xs text-muted">{formatBytes(f.size)}</span>
              {renderExtra?.(f, i)}
              <button
                type="button"
                aria-label={`Remove ${f.name}`}
                className="rounded p-1 text-muted hover:bg-slate-100"
                onClick={() => onChange(files.filter((_, j) => j !== i))}
                disabled={disabled}
              >
                <X className="h-4 w-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
