import { describe, expect, it } from 'vitest'

import { guessMainFile } from '@/lib/mainFile'

// File names follow a real tender pack's naming pattern; sizes are illustrative.
const PACK = [
  { name: 'Invitation Letter -T00001.docx.pdf', size: 261_000 },
  { name: 'T00001 - Attachments.pdf', size: 2_900_000 },
  { name: 'T00001 - FILE NO.2 - TENDER EVALUATION CRITERIA.pdf', size: 437_000 },
  { name: 'T00001 - FILE NO.3 - FORMS AND CONTRACT.pdf', size: 257_000 },
  { name: 'T00001_FILE NO.1 - SPEC SCOPE OF WORK.pdf', size: 490_000 },
  { name: 'Appendix 7 - Schedule of Rates.xlsx', size: 19_000 },
  { name: 'FOT-T00001.pdf', size: 109_000 },
]

describe('main document suggestion', () => {
  it('picks the scope of work, not the largest or the first file', () => {
    expect(PACK[guessMainFile(PACK)]!.name).toContain('SPEC SCOPE OF WORK')
  })

  it('gives the same answer whatever order the files were picked in', () => {
    const reversed = [...PACK].reverse()
    const shuffled = [PACK[3]!, PACK[0]!, PACK[6]!, PACK[4]!, PACK[1]!, PACK[5]!, PACK[2]!]
    for (const files of [reversed, shuffled]) expect(files[guessMainFile(files)]!.name).toContain('SCOPE OF WORK')
  })

  it('falls back to the larger document when names say nothing', () => {
    expect(guessMainFile([{ name: 'a.pdf', size: 10 }, { name: 'b.pdf', size: 99 }])).toBe(1)
    expect(guessMainFile([])).toBe(0)
  })
})
