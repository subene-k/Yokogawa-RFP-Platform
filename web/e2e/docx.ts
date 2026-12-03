/** Shared test helper: read the parts of a DOCX (a ZIP file) without extra dependencies. */
import { inflateRawSync } from 'node:zlib'

export function docxParts(buf: Buffer): Map<string, string> {
  // End of central directory record: last 22+ bytes, signature 0x06054b50.
  let eocd = -1
  for (let i = buf.length - 22; i >= Math.max(0, buf.length - 66_000); i--) {
    if (buf.readUInt32LE(i) === 0x06054b50) {
      eocd = i
      break
    }
  }
  if (eocd < 0) throw new Error('not a ZIP file')
  const count = buf.readUInt16LE(eocd + 10)
  let p = buf.readUInt32LE(eocd + 16)
  const parts = new Map<string, string>()
  for (let n = 0; n < count; n++) {
    if (buf.readUInt32LE(p) !== 0x02014b50) throw new Error('bad central directory')
    const method = buf.readUInt16LE(p + 10)
    const size = buf.readUInt32LE(p + 20)
    const nameLen = buf.readUInt16LE(p + 28)
    const extraLen = buf.readUInt16LE(p + 30)
    const commentLen = buf.readUInt16LE(p + 32)
    const local = buf.readUInt32LE(p + 42)
    const name = buf.toString('utf8', p + 46, p + 46 + nameLen)
    const dataStart = local + 30 + buf.readUInt16LE(local + 26) + buf.readUInt16LE(local + 28)
    const raw = buf.subarray(dataStart, dataStart + size)
    if (name.endsWith('.xml') || name.endsWith('.rels')) {
      parts.set(name, (method === 8 ? inflateRawSync(raw) : raw).toString('utf8'))
    } else {
      parts.set(name, '')
    }
    p += 46 + nameLen + extraLen + commentLen
  }
  return parts
}

/** Visible text of a WordprocessingML part (w:t runs joined). */
export function wordText(xml: string): string {
  return [...xml.matchAll(/<w:t(?:\s[^>]*)?>([^<]*)<\/w:t>/g)].map((m) => m[1]).join('')
}
