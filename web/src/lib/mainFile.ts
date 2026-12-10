/** Suggests which uploaded file is the tender's main document, from its name, type and size.
 *
 * The answer depends only on the files, never on the order they were picked in, so the same upload always gets the
 * same suggestion. The user can still choose another file. */

const MAIN_WORDS = [
  'scope of work', 'sow', 'specification', 'spec', 'technical', 'requirement', 'rfq', 'rfp', 'itt', 'invitation to tender',
  'enquiry', 'inquiry', 'tender document', 'request for',
]
const SUPPORT_WORDS = [
  'invitation letter', 'cover letter', 'letter', 'attachment', 'appendix', 'annex', 'schedule of rates', 'price', 'pricing',
  'form', 'contract', 'evaluation', 'criteria', 'addendum', 'amendment', 'clarification', 'bond', 'fot', 'drawing',
  'vendor list', 'instructions to', 'nda', 'terms and conditions',
]

const has = (name: string, word: string) => new RegExp(`(^|[^a-z])${word.replace(/ /g, '[ _.-]+')}`).test(name)

export function mainFileScore(file: { name: string }): number {
  const name = file.name.toLowerCase()
  const ext = name.split('.').pop() ?? ''
  const main = MAIN_WORDS.filter((w) => has(name, w)).length
  let score = main ? 10 + main : 0
  if (SUPPORT_WORDS.some((w) => has(name, w))) score -= 8
  if (['pdf', 'docx', 'doc'].includes(ext)) score += 3
  else if (['xlsx', 'xls', 'csv', 'msg', 'eml', 'zip', 'png', 'jpg', 'jpeg'].includes(ext)) score -= 3
  return score
}

/** Index of the suggested main document (0 when there are no files). Ties: the larger file, then the name. */
export function guessMainFile(files: { name: string; size: number }[]): number {
  let best = 0
  for (let i = 1; i < files.length; i++) {
    const a = files[i]
    const b = files[best]
    if (!a || !b) continue
    const d = mainFileScore(a) - mainFileScore(b)
    if (d > 0 || (d === 0 && (a.size > b.size || (a.size === b.size && a.name.localeCompare(b.name) < 0)))) best = i
  }
  return best
}
