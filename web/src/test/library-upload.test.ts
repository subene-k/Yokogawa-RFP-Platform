import { describe, expect, it } from 'vitest'

import { UPLOAD_BATCH_BYTES, UPLOAD_BATCH_FILES, uploadBatches } from '@/pages/library/library.api'

const file = (name: string, size: number) => ({ file: new File([new Uint8Array(size)], name), relativePath: `pack/${name}` })

describe('library folder upload batching', () => {
  it('splits by file count and by size, keeping order and relative paths', () => {
    const many = Array.from({ length: UPLOAD_BATCH_FILES * 2 + 3 }, (_, i) => file(`f${i}.pdf`, 10))
    const byCount = uploadBatches(many)
    expect(byCount.map((b) => b.length)).toEqual([UPLOAD_BATCH_FILES, UPLOAD_BATCH_FILES, 3])
    expect(byCount.flat().map((e) => e.relativePath)).toEqual(many.map((e) => e.relativePath))

    const big = [file('a.pdf', UPLOAD_BATCH_BYTES - 100), file('b.pdf', 200), file('c.pdf', 50)]
    expect(uploadBatches(big).map((b) => b.map((e) => e.file.name))).toEqual([['a.pdf'], ['b.pdf', 'c.pdf']])
  })

  it('sends a file larger than the batch size on its own', () => {
    const huge = [file('small.pdf', 10), file('huge.pdf', UPLOAD_BATCH_BYTES + 1), file('next.pdf', 10)]
    expect(uploadBatches(huge).map((b) => b.length)).toEqual([1, 1, 1])
    expect(uploadBatches([])).toEqual([])
  })
})
