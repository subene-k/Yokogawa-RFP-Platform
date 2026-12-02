/**
 * Phase 5 browser E2E: Content Library upload (indexed with the self-hosted bge-m3 embedder) -> approve -> search ->
 * RFP response guidelines -> AI draft with references and an unsupported-paragraph flag (mock AI provider, D-039)
 * -> refine -> library match used as starting point -> approve -> publish to library -> bulk "Draft all pending".
 * Fictional data only (prefix "E2E "), local dev stack only.
 */
import { expect, test, type Page } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RUN = Date.now().toString(36)
// A made-up product word unique to this run, so this run's brochure is the best match for its requirement even
// when earlier runs left similar content in the library.
const TERM = `Zentrix${RUN}`

// Checks the mock provider's deterministic answers ([MOCK ...] text, fixed verdicts): run with E2E_AI=mock against a
// stack started with YRFP_GW_PROVIDER=mock. Skipped against a live-AI stack (also avoids billed calls).
test.skip(process.env.E2E_AI !== 'mock', 'Needs the mock AI provider: set E2E_AI=mock and YRFP_GW_PROVIDER=mock')
test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from infra/docker/.env)')

async function signIn(page: Page) {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(ADMIN_EMAIL)
  await page.getByLabel('Password').fill(ADMIN_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()
}

test('library content is indexed, searched and used for cited AI drafts', async ({ page }) => {
  test.setTimeout(240_000)
  await signIn(page)

  // 1. Add a fictional brochure to the DES library for DES - TMS, approved on upload.
  await page.getByRole('link', { name: 'Content Library' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Content Library' })).toBeVisible()
  await page.getByRole('button', { name: 'Add to library' }).click()
  const up = page.getByRole('dialog', { name: 'Add to library' })
  await up.getByLabel('Business domain').selectOption('DES')
  await up.getByRole('checkbox', { name: 'DES - TMS' }).check()
  await up.getByLabel('Folder (optional)').fill(`E2E ${RUN}`)
  await up.getByLabel('Library files').setInputFiles({
    name: `E2E brochure ${RUN}.txt`,
    mimeType: 'text/plain',
    buffer: Buffer.from(
      `Fictional terminal brochure ${RUN}\n\nThe ${TERM} overfill protection on every truck loading bay is certified to SIL 2 per IEC 61511.\n\n` +
        'Operator screens are available in English and Arabic.',
    ),
  })
  await up.getByLabel(/Approve now/).check()
  await up.getByRole('button', { name: 'Upload' }).click()
  await expect(page.getByText('1 item(s) added.')).toBeVisible()

  // 2. Indexed (bge-m3) and approved; open the item: tags, proposal type, preview.
  await page.getByLabel('Search by name').fill(`E2E brochure ${RUN}`)
  const row = page.getByTestId('library-row').filter({ hasText: `E2E brochure ${RUN}` })
  await expect(row).toBeVisible()
  await expect(row.getByText('Approved')).toBeVisible()
  await expect(row.getByText(/Queued|Indexing/)).toHaveCount(0, { timeout: 120_000 })
  await row.click()
  const item = page.getByRole('dialog', { name: `E2E brochure ${RUN}` })
  await expect(item.getByText('Indexed')).toBeVisible()
  await expect(item.getByText('bge-m3')).toBeVisible()
  await expect(item.getByTestId('library-preview')).toContainText('SIL 2')
  await item.getByRole('button', { name: 'Close' }).first().click()

  // 3. Semantic search finds the passage.
  await page.getByRole('tab', { name: 'Search content' }).click()
  // The run's unique product term keeps this test independent of real content already in the library.
  await page.getByLabel('Search library content').fill(`${TERM} safety integrity level of the overfill protection`)
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  // Up to 30 s: while a bulk load is indexing, the CPU embedder answers queries in seconds instead of ~0.2 s.
  await expect(page.getByRole('list', { name: 'Search results' }).getByText(`E2E brochure ${RUN}`).first()).toBeVisible({ timeout: 30_000 })

  // 4. An RFP with a requirement; set response guidelines on the Settings tab.
  await page.getByRole('link', { name: 'RFPs', exact: true }).click()
  await page.getByRole('button', { name: 'New RFP' }).first().click()
  const dialog = page.getByRole('dialog', { name: 'New RFP' })
  await dialog.getByLabel('Title').fill(`E2E Drafting ${RUN}`)
  await dialog.getByRole('checkbox', { name: 'DES - TMS' }).check()
  await dialog.getByRole('button', { name: 'Create RFP' }).click()
  await expect(page.getByRole('heading', { level: 1, name: `E2E Drafting ${RUN}` })).toBeVisible()
  await page.getByRole('tab', { name: 'Settings' }).click()
  await page.getByLabel('Response guidelines').fill('Always state the SIL level and the standard.')
  await page.getByRole('button', { name: 'Save guidelines' }).click()
  await expect(page.getByText('Guidelines saved.')).toBeVisible()

  await page.getByRole('tab', { name: 'Requirements' }).click()
  for (const [name, text] of [
    ['Overfill protection', `The ${TERM} overfill protection of each truck loading bay shall be SIL rated.`],
    ['Operator language', 'Operator screens shall be available in Arabic.'],
  ]) {
    await page.getByRole('button', { name: 'Add Section' }).click()
    const add = page.getByRole('dialog', { name: 'Add section' })
    await add.getByLabel('Name').fill(name)
    await add.getByLabel('Requirement text').fill(text)
    await add.getByRole('button', { name: 'Add', exact: true }).click()
    await expect(page.getByText('Section added.')).toBeVisible()
  }
  const table = page.getByRole('table', { name: 'RFP sections' })

  // 5. AI draft: references, unsupported paragraph flag, guidelines version; then refine.
  await table.getByText('Overfill protection', { exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Relevant library content' })).toBeVisible()
  // Matches come from approved TMS content of this domain. Once real proposals are loaded they rank above the test
  // brochure, so only relevance is checked here (domain / type / approval filtering is covered by backend tests).
  await expect(page.getByRole('list', { name: 'Library matches' }).getByRole('button', { name: 'Use as starting point' }).first()).toBeVisible({ timeout: 30_000 })
  await page.getByRole('button', { name: 'Draft with AI' }).click()
  await expect(page.getByText('AI draft', { exact: true })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByTestId('response-body')).toContainText('[MOCK draft]')
  await expect(page.getByText('No sources — verify before approving')).toBeVisible()
  await expect(page.getByText('guidelines v1')).toBeVisible()
  await page.getByText(/References \([1-9]\d*\)/).click()
  await page.getByLabel('Ask AI to refine').fill('Make it more concise')
  await page.getByRole('button', { name: 'Refine' }).click()
  await expect(page.getByText('AI refinement', { exact: true })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByTestId('response-body')).toContainText('[MOCK refined: Make it more concise]')

  // 6. Use a library passage as starting point, approve, publish the answer to the library.
  await page.getByRole('list', { name: 'Library matches' }).getByRole('button', { name: 'Use as starting point' }).first().click()
  await expect(page.getByText('From library', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Approve section' }).click()
  await expect(page.locator('main').getByText('Approved', { exact: true }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Publish to library' }).click()
  await expect(page.getByText('Published to the Content Library as a draft for curation.')).toBeVisible()

  // 7. Back on the grid: "Draft all pending (1)" drafts the remaining section.
  await page.getByRole('link', { name: `E2E Drafting ${RUN}` }).click()
  await page.getByRole('tab', { name: 'Requirements' }).click()
  await page.getByRole('button', { name: 'Draft all pending (1)' }).click()
  await expect(page.getByRole('button', { name: 'Draft all pending (0)' })).toBeVisible({ timeout: 60_000 })
  // "(0)" shows as soon as the section is queued; the draft itself (retrieval + AI) can take a while under load.
  await expect(table.getByText('Drafted').first()).toBeVisible({ timeout: 60_000 })

  // 8. The published answer is in the library as a draft answer.
  await page.getByRole('link', { name: 'Content Library' }).click()
  await page.getByLabel('Search by name').fill('Overfill protection')
  await expect(page.getByTestId('library-row').filter({ hasText: 'Published answer' }).first()).toBeVisible()

  // Tidy up: archive this run's test brochure so later runs start from a cleaner library.
  await page.getByLabel('Search by name').fill(`E2E brochure ${RUN}`)
  await page.getByTestId('library-row').filter({ hasText: `E2E brochure ${RUN}` }).click()
  await page.getByRole('dialog', { name: `E2E brochure ${RUN}` }).getByRole('button', { name: 'Archive' }).click()
  await expect(page.getByText('Archived.')).toBeVisible()
})
