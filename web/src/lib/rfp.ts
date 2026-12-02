import type { Tone } from '@/components/ui/Badge'

/** RFP status labels and badge tones (Emplay uses uppercase badges such as EXTRACTED / IN PROGRESS). */
export const RFP_STATUS: Record<string, { label: string; tone: Tone }> = {
  new: { label: 'New', tone: 'info' },
  extracting: { label: 'Extracting', tone: 'warning' },
  extracted: { label: 'Extracted', tone: 'brand' },
  drafting: { label: 'Drafting', tone: 'warning' },
  in_progress: { label: 'In progress', tone: 'info' },
  in_review: { label: 'In review', tone: 'warning' },
  approved: { label: 'Approved', tone: 'success' },
  submitted: { label: 'Submitted', tone: 'neutral' },
}

export const OUTCOME_LABEL: Record<string, string> = { won: 'Won', lost: 'Lost', no_decision: 'No decision' }

/** Structured outcome details (Phase 10, win-loss analysis); keys match the API. */
export const REASON_CODE_LABEL: Record<string, string> = {
  price: 'Price',
  technical_fit: 'Technical fit',
  compliance_gap: 'Compliance gap',
  delivery_time: 'Delivery time',
  references_experience: 'References / experience',
  relationship_incumbent: 'Relationship / incumbent',
  local_content: 'Local content',
  scope_cancelled: 'Scope changed or cancelled',
  other: 'Other',
}
export const PRICE_POSITION_LABEL: Record<string, string> = { lower: 'Lower than winner', similar: 'Similar', higher: 'Higher than winner', unknown: 'Unknown' }
export const DECISION_LABEL: Record<string, string> = { undecided: 'Not decided', bid: 'Bid', no_bid: 'No bid' }

export const FILE_ROLE: Record<string, { label: string; description: string }> = {
  main: { label: 'Main document', description: 'The requirement list is built from this file' },
  tender_file: { label: 'Tender file', description: 'Buyer-issued document for this RFP' },
  knowledge_base: { label: 'Knowledge-base', description: 'Our own reference material for this RFP' },
  reference_only: { label: 'Reference only', description: 'Kept for reference; not used for drafting' },
}

export const SCAN_STATUS: Record<string, { label: string; tone: Tone }> = {
  clean: { label: 'Scanned', tone: 'success' },
  skipped: { label: 'Not scanned (dev)', tone: 'neutral' },
  pending: { label: 'Scanning', tone: 'warning' },
  failed: { label: 'Scan failed', tone: 'danger' },
  infected: { label: 'Blocked', tone: 'danger' },
}

export const ACCEPTED_FILE_TYPES = '.pdf,.docx,.xlsx,.pptx,.doc,.xls,.msg,.zip,.txt,.md,.csv,.eml'

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  const units = ['KB', 'MB', 'GB']
  let v = n / 1024
  let i = 0
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(v >= 10 ? 0 : 1)} ${units[i]}`
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

/** Days until a deadline (negative when overdue), compared by calendar day. */
export function daysUntil(value: string | null | undefined, now: Date = new Date()): number | null {
  if (!value) return null
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return null
  const day = (x: Date) => Date.UTC(x.getFullYear(), x.getMonth(), x.getDate())
  return Math.round((day(d) - day(now)) / 86_400_000)
}

export function dueLabel(value: string | null | undefined, now: Date = new Date()): { text: string; tone: Tone } | null {
  const days = daysUntil(value, now)
  if (days === null) return null
  if (days < 0) return { text: `${-days}d overdue`, tone: 'danger' }
  if (days === 0) return { text: 'Due today', tone: 'warning' }
  if (days <= 7) return { text: `Due in ${days}d`, tone: 'warning' }
  return { text: `Due in ${days}d`, tone: 'neutral' }
}

/** Value for <input type="datetime-local"> from an ISO string, in the user's local time. */
export function toLocalInput(value: string | null | undefined): string {
  if (!value) return ''
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** ISO string (UTC) from a datetime-local value, or null when empty. */
export function fromLocalInput(value: string): string | null {
  if (!value) return null
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? null : d.toISOString()
}
