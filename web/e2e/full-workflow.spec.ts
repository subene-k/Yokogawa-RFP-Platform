/**
 * Phase 11 full-workflow E2E: one tender from creation to recorded outcome, in the browser.
 *
 * Create (UI, with a PDF) → requirements → answer, submit and approve (UI) → export readiness → generate the DOCX
 * (chapters kept as in the template, so no AI call; runs on the live and the mock stack) → check the document's
 * formatting (styles, headings, table of contents field, header / footer, no unfilled placeholders, the answers) →
 * mark as submitted → record a win → Win-Loss and the audit log show it → archive. Fictional data only.
 */
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { expect, test, type Page } from '@playwright/test'

import { docxParts, wordText } from './docx'
import { pdf } from './pdf'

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

async function templateKeepingChapters(page: Page, name: string) {
  await page.goto('/settings/export-templates')
  await page.getByRole('button', { name: 'Upload template' }).click()
  const dialog = page.getByRole('dialog', { name: 'Upload export template' })
  await dialog.getByLabel('Word file').setInputFiles({ name: 'tms.docx', mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', buffer: TMS })
  await dialog.getByLabel('Name').fill(name)
  await dialog.getByLabel('Business domain').selectOption('DES')
  await dialog.getByRole('button', { name: 'Upload and analyse' }).click()
  const manifest = page.getByRole('dialog', { name: new RegExp(`${name} — v1`) })
  await expect(manifest.getByRole('list', { name: 'Template chapters' }).getByRole('listitem')).toHaveCount(7)
  for (const chapter of ['Executive Summary', 'Proposed Solution', 'Scope of Supply']) {
    await manifest.getByLabel(`Fill mode for ${chapter}`).selectOption('keep')
  }
  await manifest.getByRole('tab', { name: /Placeholders/ }).click()
  await manifest.getByLabel('Binding for <<Revision>>').selectOption('constant')
  await manifest.getByLabel('Fixed text for <<Revision>>').fill('A')
  await manifest.getByRole('button', { name: 'Save & Accept' }).click()
  await expect(manifest.getByText('Active', { exact: true })).toBeVisible()
  await page.keyboard.press('Escape')
}

test('tender from creation to recorded win, with export formatting checks', async ({ page }) => {
  test.setTimeout(420_000)
  await signIn(page)
  const templateName = `E2E Full-flow template ${RUN}`
  await templateKeepingChapters(page, templateName)

  // 1. Create the RFP in the UI with a tender PDF.
  const title = `E2E Full flow ${RUN}`
  await page.goto('/')
  await page.getByRole('button', { name: 'New RFP' }).first().click()
  const dialog = page.getByRole('dialog', { name: 'New RFP' })
  await dialog.getByLabel('Title').fill(title)
  await dialog.getByRole('checkbox', { name: 'DES - TMS' }).check()
  await dialog.getByLabel('Customer / issuer').fill('Fictional Harbour Terminals')
  await dialog.getByLabel('Reference number').fill(`RFQ-FULL-${RUN}`)
  await dialog.locator('input[type=file]').setInputFiles([
    { name: 'Tender specification.pdf', mimeType: 'application/pdf', buffer: pdf('The Contractor shall supply redundant controllers and train eight operators.') },
  ])
  await dialog.getByRole('button', { name: 'Upload & create' }).click()
  await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
  const rfpId = page.url().match(/rfps\/([0-9a-f-]{36})/)![1]!

  // 2. Wait for requirement extraction to finish (the live AI may add requirements from the PDF), then add two by hand.
  // "none" only counts when AI is off: with AI on, extraction is queued once the file is processed.
  await expect
    .poll(
      async () => {
        const x = await (await page.request.get(`/api/v1/rfps/${rfpId}/extraction`, { headers: h })).json()
        return x.aiEnabled ? x.status : 'ready'
      },
      { timeout: 300_000, intervals: [3_000] },
    )
    .toMatch(/^(ready|failed)$/)
  const sections: string[] = []
  for (const [name, text] of [['Redundancy', 'Controllers shall be redundant.'], ['Training', 'The Contractor shall train eight operators.']]) {
    const r = await page.request.post(`/api/v1/rfps/${rfpId}/sections`, { headers: h, data: { name, requirementText: text, requiredLevel: 'mandatory' } })
    expect(r.status()).toBe(201)
    sections.push((await r.json()).id as string)
  }

  // 3. Answer, submit and approve the first one in the UI; the second through the API.
  await page.goto(`/rfps/${rfpId}/sections/${sections[0]}`)
  await expect(page.getByText('Controllers shall be redundant.')).toBeVisible()
  await page.getByRole('button', { name: 'Write answer' }).click()
  await page.getByLabel('Response text').fill(`Dual redundant controllers with hot standby (${RUN}).`)
  await page.getByRole('button', { name: 'Save as new version' }).click()
  await expect(page.getByTestId('response-body')).toContainText('hot standby')
  await page.getByRole('button', { name: 'Submit for review' }).click()
  await expect(page.locator('main').getByText('Submitted', { exact: true }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Approve section' }).click()
  await expect(page.locator('main').getByText('Approved', { exact: true }).first()).toBeVisible()
  const s2 = sections[1]!
  expect((await page.request.post(`/api/v1/sections/${s2}/responses`, { headers: h, data: { body: 'A five-day operator course for eight operators at site.' } })).status()).toBe(201)
  expect((await page.request.post(`/api/v1/sections/${s2}/submit`, { headers: h })).status()).toBe(200)
  expect((await page.request.post(`/api/v1/sections/${s2}/approve`, { headers: h, data: {} })).status()).toBe(200)
  // Requirements the AI extracted from the PDF get a short approved answer too, so the whole RFP is approved.
  const listed = (await (await page.request.get(`/api/v1/rfps/${rfpId}/sections`, { headers: h })).json()).items as { id: string; status: string | null }[]
  for (const s of listed.filter((x) => x.status && !['approved', 'acknowledged', 'confirmed'].includes(x.status))) {
    await page.request.post(`/api/v1/sections/${s.id}/responses`, { headers: h, data: { body: 'Included in our scope of supply.' } })
    expect((await page.request.post(`/api/v1/sections/${s.id}/approve`, { headers: h, data: {} })).status()).toBe(200)
  }

  // 4. Export: ready without override, generate, download.
  await page.goto(`/rfps/${rfpId}?tab=export`)
  const select = page.getByLabel('Template')
  await select.selectOption((await select.locator('option', { hasText: templateName }).getAttribute('value'))!)
  await page.getByLabel('<<Yokogawa Ref>>').fill(`TLS-FULL-${RUN}`)
  await expect(page.getByLabel('Export readiness')).toContainText('Ready to export')
  await page.getByRole('button', { name: 'Generate export' }).click()
  const v1 = page.getByTestId('export-version').first()
  await expect(v1).toContainText('ready', { timeout: 120_000 })
  const downloading = page.waitForEvent('download')
  await v1.getByRole('button', { name: 'DOCX' }).click()
  const file = await (await downloading).path()
  const parts = docxParts(readFileSync(file!))

  // 5. Export formatting: the template's structure survives and every value is filled.
  const body = parts.get('word/document.xml') ?? ''
  const text = wordText(body)
  expect(parts.has('word/styles.xml')).toBeTruthy()
  // the template's own chapter style (YKGHeading1) and built-in sub-headings are kept, not replaced
  expect(parts.get('word/styles.xml')).toMatch(/w:styleId="YKGHeading1"/)
  expect(body).toMatch(/<w:pStyle w:val="YKGHeading1"\/><\/w:pPr><w:r><w:t>Response to Customer Requirements</)
  expect(body).toMatch(/<w:pStyle w:val="Heading2"\/><\/w:pPr><w:r><w:t>M\d+ Redundancy</)
  expect(body).toMatch(/<w:headerReference [^>]*\/>/)
  // answers appear in requirement order, after the response chapter heading
  const chapter = text.indexOf('Response to Customer Requirements')
  expect(chapter).toBeGreaterThan(0)
  expect(text.search(/M\d+ Redundancy/)).toBeGreaterThan(chapter)
  expect(text.search(/M\d+ Training/)).toBeGreaterThan(text.search(/M\d+ Redundancy/))
  expect(body).toMatch(/TOC \\o/) // table of contents field kept
  expect([...parts.keys()].some((k) => /^word\/header\d*\.xml$/.test(k))).toBeTruthy()
  expect([...parts.keys()].some((k) => /^word\/footer\d*\.xml$/.test(k))).toBeTruthy()
  expect(parts.has('word/vbaProject.bin')).toBeFalsy()
  expect(text).toContain(`TLS-FULL-${RUN}`)
  expect(text).toContain(`Dual redundant controllers with hot standby (${RUN}).`)
  expect(text).toContain('A five-day operator course for eight operators at site.')
  expect(text).not.toMatch(/<<|>>|\{\{|\}\}|«|»/)
  for (const [name, xml] of parts) {
    if (/^word\/(header|footer)\d*\.xml$/.test(name)) expect(wordText(xml)).not.toMatch(/<<|\{\{/)
  }

  // 6. Submit to the buyer and record a win.
  await page.goto(`/rfps/${rfpId}`)
  await page.getByRole('button', { name: 'Mark as submitted' }).click()
  await expect(page.getByText('Marked as submitted to the buyer.')).toBeVisible()
  await page.getByRole('button', { name: 'Record outcome' }).click()
  const outcome = page.getByRole('dialog', { name: 'Record outcome' })
  await outcome.getByLabel('Outcome').selectOption('won')
  await outcome.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Outcome recorded.')).toBeVisible()

  // 7. Win-Loss lists it; the audit log has the export and the outcome.
  await page.goto('/dashboard/win-loss')
  await expect(page.getByRole('table', { name: 'Recent outcomes' })).toContainText(title)
  const audit = await page.request.get(`/api/v1/audit?entityId=${rfpId}&pageSize=100`, { headers: h })
  expect(audit.ok()).toBeTruthy()
  expect(JSON.stringify(await audit.json())).toMatch(/"rfp\.outcome"/)
  const exportsList = await (await page.request.get(`/api/v1/rfps/${rfpId}/exports`, { headers: h })).json()
  const exportId = (Array.isArray(exportsList) ? exportsList : exportsList.items)[0].id as string
  const exportAudit = await page.request.get(`/api/v1/audit?entityType=export&entityId=${exportId}`, { headers: h })
  expect(JSON.stringify(await exportAudit.json())).toMatch(/"export\.(create|request|generate)[a-z_]*"[\s\S]*|"export\.download"/)

  // 8. Archive the test tender.
  expect((await page.request.post(`/api/v1/rfps/${rfpId}/archive`, { headers: h })).ok()).toBeTruthy()
})
