import type { ProposalType } from '@/api/types'
import { cn } from '@/lib/cn'

interface Props {
  types: ProposalType[]
  value: string[]
  onChange: (codes: string[]) => void
  /** Codes that are shown as selected but cannot be changed (types of domains the user is not in). */
  locked?: { code: string; name: string; domainCode: string }[]
  disabled?: boolean
  error?: string
  id?: string
}

/**
 * Choose one or more proposal types, grouped by business domain. Selecting types from more than one domain makes
 * a joint RFP that is visible in each of those domains.
 */
export function ProposalTypePicker({ types, value, onChange, locked = [], disabled, error, id = 'proposal-types' }: Props) {
  const groups = new Map<string, ProposalType[]>()
  for (const t of types) groups.set(t.domainCode, [...(groups.get(t.domainCode) ?? []), t])
  const toggle = (code: string) => onChange(value.includes(code) ? value.filter((c) => c !== code) : [...value, code])
  const selectedDomains = new Set([
    ...types.filter((t) => value.includes(t.code)).map((t) => t.domainCode),
    ...locked.map((l) => l.domainCode),
  ])

  return (
    <fieldset aria-describedby={error ? `${id}-error` : `${id}-hint`} className="space-y-2">
      <legend className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">
        Proposal type <span className="text-red-600">*</span>
      </legend>
      <div className="flex flex-wrap gap-4">
        {[...groups.entries()].map(([domain, list]) => (
          <div key={domain} className="min-w-40 rounded-md border border-border p-2">
            <p className="mb-1 text-[11px] font-semibold tracking-wide text-muted uppercase">{domain}</p>
            {list.map((t) => (
              <label key={t.code} className={cn('flex items-start gap-2 py-0.5 text-sm', disabled && 'opacity-60')} title={t.description ?? undefined}>
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={value.includes(t.code)}
                  onChange={() => toggle(t.code)}
                  disabled={disabled}
                  aria-label={t.name}
                />
                <span>{t.name}</span>
              </label>
            ))}
          </div>
        ))}
        {locked.length > 0 && (
          <div className="min-w-40 rounded-md border border-dashed border-border p-2">
            <p className="mb-1 text-[11px] font-semibold tracking-wide text-muted uppercase">Other domains</p>
            {locked.map((l) => (
              <p key={l.code} className="py-0.5 text-sm text-muted">
                {l.name} <span className="text-xs">(kept)</span>
              </p>
            ))}
          </div>
        )}
      </div>
      {error ? (
        <p id={`${id}-error`} className="text-xs text-red-700">
          {error}
        </p>
      ) : (
        <p id={`${id}-hint`} className="text-xs text-muted">
          Select one or more. The AI uses the knowledge and context of each selected type.
          {selectedDomains.size > 1 && ' Joint RFP: visible to the team in each selected domain.'}
        </p>
      )}
    </fieldset>
  )
}
