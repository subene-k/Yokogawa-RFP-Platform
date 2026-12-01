/** Phase 3 browser E2E: upload -> background processing -> Assets status/explainer -> Summary tab. */
import { expect, test } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RUN = Date.now().toString(36)

test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from backend/.env)')

/** Minimal fictional PDF with one text page. */
function pdf(text: string): Buffer {
  const stream = `BT /F1 12 Tf 72 720 Td (${text}) Tj ET`
  const objs = [
    '1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n',
    '2 0 obj << /Type /Pages /Kids [4 0 R] /Count 1 >> endobj\n',
    '3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n',
    '4 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents 5 0 R >> endobj\n',
    `5 0 obj << /Length ${stream.length} >> stream\n${stream}\nendstream endobj\n`,
  ]
  let body = '%PDF-1.4\n'
  const offsets: number[] = []
  for (const o of objs) {
    offsets.push(body.length)
    body += o
  }
  const xref = body.length
  body += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n` + offsets.map((o) => `${String(o).padStart(10, '0')} 00000 n \n`).join('')
  body += `trailer << /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(body, 'latin1')
}

test('uploaded tender is processed and summarised', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(ADMIN_EMAIL)
  await page.getByLabel('Password').fill(ADMIN_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()

  await page.getByRole('button', { name: 'New RFP' }).first().click()
  const dialog = page.getByRole('dialog', { name: 'New RFP' })
  await dialog.getByLabel('Title').fill(`E2E Summary ${RUN}`)
  await dialog.getByRole('checkbox', { name: 'DES - TMS' }).check()
  await dialog.locator('input[type=file]').setInputFiles([
    { name: 'Scope of work.pdf', mimeType: 'application/pdf', buffer: pdf('The Contractor shall supply a terminal automation system.') },
  ])
  await dialog.getByRole('button', { name: 'Upload & create' }).click()
  await expect(page.getByRole('heading', { level: 1, name: `E2E Summary ${RUN}` })).toBeVisible()

  // Summary tab: either the AI summary (AI enabled) or the clear "AI is not enabled" state - never fake content.
  const summaryOrDisabled = page.getByRole('heading', { name: /Solicitation|AI is not enabled/ }).first()
  await expect(summaryOrDisabled).toBeVisible({ timeout: 45_000 })
  if (await page.getByRole('heading', { name: 'Solicitation' }).isVisible()) {
    await expect(page.getByText(/AI-generated/)).toBeVisible()
  }

  // Assets tab: processed, with page count; AI explainer can be confirmed when present.
  await page.getByRole('tab', { name: 'Assets' }).click()
  await expect(page.getByText('Processed').first()).toBeVisible({ timeout: 45_000 })
  await expect(page.getByText(/1 page/).first()).toBeVisible()
  const confirm = page.getByRole('button', { name: 'Confirm' })
  if (await confirm.count()) {
    await confirm.first().click()
    await expect(page.getByText('Confirmed').first()).toBeVisible()
  }
})
