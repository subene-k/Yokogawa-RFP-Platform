/**
 * Phase 12 browser E2E: the master proposal TOC (DES-TMS). Fictional data only (prefix "E2E "), local dev stack only.
 *
 * - Codes set by a person (no AI): outline sections with their reason, exclude with a reason, internal draft without
 *   AI drafting, compliance workbook download, customer export blocked until the open points are settled.
 *   Runs against any stack (D-070).
 * - Master-code tagging and section drafting with the mock provider: only with E2E_AI=mock.
 */
import { expect, test, type Page } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RUN = Date.now().toString(36)
const h = { 'X-Requested-With': 'yrfp' }

test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from infra/docker/.env)')

async function signIn(page: Page) {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(ADMIN_EMAIL)
  await page.getByLabel('Password').fill(ADMIN_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()
}

const CLAUSES: [string, string, string][] = [
  ['Gate entry', 'The system shall verify drivers and vehicles at the gate.', 'D2'],
  ['Loading bays', 'The system shall control truck loading at the bays.', 'D3'],
  ['Quality plan', 'The contractor shall hold FAT and SAT.', 'H7'],
  ['Fence', 'The contractor shall paint the boundary fence.', 'U1'],
]

async function tender(page: Page, title: string, codes: boolean): Promise<string> {
  const data = JSON.stringify({ title, proposalTypes: ['DES-TMS'], customer: 'Fictional Harbour Terminals', referenceNumber: 'RFQ-E2E' })
  const rfp = await page.request.post('/api/v1/rfps', { headers: h, multipart: { data } })
  expect(rfp.status()).toBe(201)
  const rfpId = (await rfp.json()).rfp.id as string
  for (const [name, text, code] of CLAUSES) {
    const r = await page.request.post(`/api/v1/rfps/${rfpId}/sections`, { headers: h, data: { name, requirementText: text, requiredLevel: 'mandatory' } })
    expect(r.status()).toBe(201)
    if (codes) {
      const c = await page.request.put(`/api/v1/sections/${(await r.json()).id}/master-code`, { headers: h, data: { code } })
      expect(c.status()).toBe(200)
    }
  }
  return rfpId
}

test('outline, held requirements, internal draft and blocked customer export', async ({ page }) => {
  await signIn(page)
  const rfpId = await tender(page, `E2E Outline ${RUN}`, true)
  await page.goto(`/rfps/${rfpId}?tab=outline`)

  const sections = page.getByRole('table', { name: 'Proposal sections' })
  await expect(sections.getByTestId('outline-2.4.2')).toContainText('Included')
  await expect(sections.getByTestId('outline-2.4.4')).toContainText('Excluded')
  await expect(sections.getByTestId('outline-2.4.2')).toContainText('Triggered')
  await expect(page.getByText('Fence', { exact: false }).first()).toBeVisible() // held as unmapped, not forced

  // exclude with a reason
  await sections.getByTestId('outline-2.4.2').getByRole('button', { name: 'Exclude' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel(/Reason/).fill('Gate system supplied by others')
  await dialog.getByRole('button', { name: 'Exclude' }).click()
  await expect(sections.getByTestId('outline-2.4.2')).toContainText('Excluded by')

  // master codes on the Requirements tab
  await page.goto(`/rfps/${rfpId}?tab=requirements`)
  await expect(page.getByLabel(/Master code of/).first()).toBeVisible()

  // internal draft without AI drafting
  await page.goto(`/rfps/${rfpId}?tab=outline`)
  await page.getByLabel(/Write the 'Generated' text with AI/).uncheck()
  await page.getByRole('button', { name: 'Internal draft' }).click()
  await page.goto(`/rfps/${rfpId}?tab=export`)
  const v1 = page.getByTestId('export-version').first()
  await expect(v1).toContainText('ready', { timeout: 120_000 })
  const docx = page.waitForEvent('download')
  await v1.getByRole('button', { name: 'DOCX' }).click()
  expect((await docx).suggestedFilename()).toMatch(/internal draft\)\.docx$/)
  const xlsx = page.waitForEvent('download')
  await v1.getByRole('button', { name: 'XLSX' }).click()
  expect((await xlsx).suggestedFilename()).toMatch(/compliance \(internal draft\)\.xlsx$/)
  await v1.getByRole('button', { name: 'Preview' }).click()
  await expect(page.getByRole('dialog')).toContainText('Platform  Core: always included.')
  await page.keyboard.press('Escape')

  // the customer export stays blocked while rules, codes and the architecture are open
  await page.goto(`/rfps/${rfpId}?tab=outline`)
  await page.getByRole('button', { name: 'Customer export' }).click()
  await expect(page.getByRole('alert')).toContainText('Tender rules not confirmed')
  await expect(page.getByRole('button', { name: 'Export with open issues' })).toBeDisabled()
})

test('master-code tagging and section drafting (mock AI)', async ({ page }) => {
  test.skip(process.env.E2E_AI !== 'mock', 'Needs the mock AI provider: set E2E_AI=mock and YRFP_GW_PROVIDER=mock')
  await signIn(page)
  const rfpId = await tender(page, `E2E Outline AI ${RUN}`, false)
  await page.goto(`/rfps/${rfpId}?tab=outline`)
  await page.getByRole('button', { name: /Tag 4 untagged/ }).click()
  await expect(page.getByRole('table', { name: 'Proposal sections' }).getByTestId('outline-2.4.2')).toContainText('Included', { timeout: 60_000 })
  await expect(page.getByText('4 tagged').or(page.getByText('3 tagged'))).toBeVisible()
  await page.getByRole('button', { name: 'Internal draft' }).click()
  await page.goto(`/rfps/${rfpId}?tab=export`)
  const v1 = page.getByTestId('export-version').first()
  await expect(v1).toContainText('ready', { timeout: 120_000 })
  await v1.getByRole('button', { name: 'Preview' }).click()
  await expect(page.getByRole('dialog')).toContainText('sample text, test mode')
})
