/**
 * Phase 9 browser E2E: export templates and export. Fictional data only (prefix "E2E "), local dev stack only.
 *
 * - Template upload → manifest review → accept, then an RFP export (readiness, values, generate, download, preview,
 *   override with reason). Chapters are set to "Keep as is", so no AI call is made: runs against any stack (D-070).
 * - "Write from answers" with the mock provider: runs only with E2E_AI=mock.
 */
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { expect, test, type Page } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RUN = Date.now().toString(36)
const h = { 'X-Requested-With': 'yrfp' }
const HERE = dirname(fileURLToPath(import.meta.url))
const TMS = readFileSync(join(HERE, '..', '..', 'samples', 'export-templates', 'DES-TMS sample proposal template.docx'))

test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from infra/docker/.env)')

async function signIn(page: Page) {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(ADMIN_EMAIL)
  await page.getByLabel('Password').fill(ADMIN_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()
}

/** Upload the TMS sample through the UI and accept its manifest; `keep` sets every AI chapter to "Keep as is". */
async function uploadAndAccept(page: Page, name: string, keep: boolean) {
  await page.goto('/settings/export-templates')
  await page.getByRole('button', { name: 'Upload template' }).click()
  const dialog = page.getByRole('dialog', { name: 'Upload export template' })
  await dialog.getByLabel('Word file').setInputFiles({ name: 'tms.docx', mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', buffer: TMS })
  await dialog.getByLabel('Name').fill(name)
  await dialog.getByLabel('Business domain').selectOption('DES')
  await dialog.getByRole('button', { name: 'Upload and analyse' }).click()
  const manifest = page.getByRole('dialog', { name: new RegExp(`${name} — v1`) })
  await expect(manifest.getByRole('list', { name: 'Template chapters' }).getByRole('listitem')).toHaveCount(7)
  if (keep) {
    for (const chapter of ['Executive Summary', 'Proposed Solution', 'Scope of Supply']) {
      await manifest.getByLabel(`Fill mode for ${chapter}`).selectOption('keep')
    }
  }
  await manifest.getByRole('tab', { name: /Placeholders/ }).click()
  await expect(manifest.getByRole('table', { name: 'Placeholders' })).toContainText('<<Yokogawa Ref>>')
  await manifest.getByLabel('Binding for <<Revision>>').selectOption('constant')
  await manifest.getByLabel('Fixed text for <<Revision>>').fill('A')
  await manifest.getByRole('button', { name: 'Save & Accept' }).click()
  await expect(manifest.getByText('Active', { exact: true })).toBeVisible()
  await page.keyboard.press('Escape')
}

async function chooseTemplate(page: Page, name: string) {
  const select = page.getByLabel('Template')
  const value = await select.locator('option', { hasText: name }).getAttribute('value')
  await select.selectOption(value!)
}

async function rfpWithAnswers(page: Page, title: string): Promise<{ rfpId: string; open: string }> {
  const data = JSON.stringify({ title, proposalTypes: ['DES-TMS'], customer: 'Fictional Harbour Terminals', referenceNumber: 'RFQ-E2E' })
  const rfp = await page.request.post('/api/v1/rfps', { headers: h, multipart: { data } })
  expect(rfp.status()).toBe(201)
  const rfpId = (await rfp.json()).rfp.id as string
  const ids: string[] = []
  for (const [name, text] of [['Redundancy', 'Controllers shall be redundant.'], ['Training', 'Train twelve operators.'], ['Spare parts', 'Two years of spares.']]) {
    const r = await page.request.post(`/api/v1/rfps/${rfpId}/sections`, { headers: h, data: { name, requirementText: text, requiredLevel: 'mandatory' } })
    expect(r.status()).toBe(201)
    ids.push((await r.json()).id as string)
  }
  for (const [sid, body] of [[ids[0], 'Dual redundant controllers with hot standby.'], [ids[1], 'Five-day operator course at site.']] as const) {
    expect((await page.request.post(`/api/v1/sections/${sid}/responses`, { headers: h, data: { body } })).status()).toBe(201)
    expect((await page.request.post(`/api/v1/sections/${sid}/submit`, { headers: h })).status()).toBe(200)
    expect((await page.request.post(`/api/v1/sections/${sid}/approve`, { headers: h, data: {} })).status()).toBe(200)
  }
  return { rfpId, open: ids[2]! }
}

test('template manifest, readiness, generate, download, preview and audited override', async ({ page }) => {
  test.setTimeout(180_000)
  await signIn(page)
  const name = `E2E TMS template ${RUN}`
  await uploadAndAccept(page, name, true)
  const { rfpId, open } = await rfpWithAnswers(page, `E2E Export ${RUN}`)

  await page.goto(`/rfps/${rfpId}?tab=export`)
  await chooseTemplate(page, name)
  const readiness = page.getByLabel('Export readiness')
  await expect(readiness).toContainText('Not ready to export')
  await expect(readiness).toContainText('Requirements without an answer: 1')
  // Placeholder asked at export time.
  await page.getByLabel('<<Yokogawa Ref>>').fill('TLS-E2E-001')
  await page.getByRole('button', { name: 'Export anyway…' }).click()
  const override = page.getByRole('dialog', { name: 'Export despite open issues' })
  await override.getByLabel('Reason').fill('E2E draft for internal review')
  await override.getByRole('button', { name: 'Export with override' }).click()
  const v1 = page.getByTestId('export-version').first()
  await expect(v1).toContainText('v1')
  await expect(v1).toContainText('ready', { timeout: 120_000 })
  await expect(v1).toContainText('Override by')
  const download = page.waitForEvent('download')
  await v1.getByRole('button', { name: 'DOCX' }).click()
  expect((await download).suggestedFilename()).toMatch(/E2E Export .* v1\.docx$/)
  await v1.getByRole('button', { name: 'Preview' }).click()
  const preview = page.getByRole('dialog', { name: 'Preview — v1' })
  await expect(preview).toContainText('Response to Customer Requirements')
  await expect(preview).toContainText('Dual redundant controllers with hot standby.')
  await expect(preview).toContainText('TLS-E2E-001')
  await expect(preview).not.toContainText('<<')
  await page.keyboard.press('Escape')

  // Answer and approve the last requirement: ready without override.
  expect((await page.request.post(`/api/v1/sections/${open}/responses`, { headers: h, data: { body: 'Two years of spares included.' } })).status()).toBe(201)
  await page.request.post(`/api/v1/sections/${open}/submit`, { headers: h })
  await page.request.post(`/api/v1/sections/${open}/approve`, { headers: h, data: {} })
  await page.reload()
  await chooseTemplate(page, name)
  await page.getByLabel('<<Yokogawa Ref>>').fill('TLS-E2E-002')
  await expect(page.getByLabel('Export readiness')).toContainText('Ready to export')
  await page.getByRole('button', { name: 'Generate export' }).click()
  const v2 = page.getByTestId('export-version').first()
  await expect(v2).toContainText('v2')
  await expect(v2).toContainText('ready', { timeout: 120_000 })
  await expect(v2).not.toContainText('Override')
})

test('chapter written from approved answers (mock AI)', async ({ page }) => {
  test.skip(process.env.E2E_AI !== 'mock', 'Needs the mock AI provider: set E2E_AI=mock and YRFP_GW_PROVIDER=mock')
  test.setTimeout(180_000)
  await signIn(page)
  const name = `E2E TMS AI template ${RUN}`
  await uploadAndAccept(page, name, false)
  const { rfpId } = await rfpWithAnswers(page, `E2E Export AI ${RUN}`)
  await page.goto(`/rfps/${rfpId}?tab=export`)
  await chooseTemplate(page, name)
  await page.getByLabel('<<Yokogawa Ref>>').fill('TLS-E2E-AI')
  await page.getByRole('button', { name: 'Export anyway…' }).click()
  const override = page.getByRole('dialog', { name: 'Export despite open issues' })
  await override.getByLabel('Reason').fill('E2E mock synthesis check')
  await override.getByRole('button', { name: 'Export with override' }).click()
  const v1 = page.getByTestId('export-version').first()
  await expect(v1).toContainText('ready', { timeout: 120_000 })
  await expect(v1).toContainText('Executive Summary (written)')
  await v1.getByRole('button', { name: 'Preview' }).click()
  await expect(page.getByRole('dialog', { name: 'Preview — v1' })).toContainText('Yokogawa is pleased to submit this proposal')
})
