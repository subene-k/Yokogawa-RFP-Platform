/**
 * Phase 6 browser E2E: evidence on a requirement, gated AI compliance assessment (mock provider, D-039) with the
 * "unsupported mandatory claim is never fully compliant" rule, customer-facing statement from the AI suggestion,
 * statistics, matrix export (Excel) and the compliance vocabularies card. Fictional data only, local dev stack only.
 */
import { expect, test, type Page } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RUN = Date.now().toString(36)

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

async function answer(page: Page, text: string) {
  await page.getByRole('button', { name: 'Write answer' }).click()
  await page.getByLabel('Response text').fill(text)
  await page.getByRole('button', { name: 'Save as new version' }).click()
  await expect(page.getByTestId('response-body')).toContainText(text.slice(0, 20))
}

test('evidence, gated assessment, statement, stats and matrix export', async ({ page }) => {
  test.setTimeout(240_000)
  await signIn(page)

  // An RFP with two mandatory requirements.
  await page.getByRole('link', { name: 'RFPs', exact: true }).click()
  await page.getByRole('button', { name: 'New RFP' }).first().click()
  const dialog = page.getByRole('dialog', { name: 'New RFP' })
  await dialog.getByLabel('Title').fill(`E2E Compliance ${RUN}`)
  await dialog.getByRole('checkbox', { name: 'DES - TMS' }).check()
  await dialog.getByRole('button', { name: 'Create RFP' }).click()
  await expect(page.getByRole('heading', { level: 1, name: `E2E Compliance ${RUN}` })).toBeVisible()
  await page.getByRole('tab', { name: 'Requirements' }).click()
  for (const [name, text] of [
    ['ISO certificate', 'The bidder shall hold a valid ISO 9001 certificate.'],
    ['Arabic HMI', 'Operator screens shall be available in Arabic.'],
  ]) {
    await page.getByRole('button', { name: 'Add Section' }).click()
    const add = page.getByRole('dialog', { name: 'Add section' })
    await add.getByLabel('Name').fill(name)
    await add.getByLabel('Requirement text').fill(text)
    await add.getByRole('button', { name: 'Add', exact: true }).click()
    await expect(page.getByText('Section added.')).toBeVisible()
  }

  // Compliance is gated until every requirement has an answer.
  await page.getByRole('tab', { name: 'Compliance' }).click()
  await expect(page.getByText(/2 still without one/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Assess all' })).toBeDisabled()

  // Answer both; attach an evidence file to the first one.
  const table = () => page.getByRole('table', { name: 'Compliance matrix' })
  await table().getByRole('link', { name: 'ISO certificate' }).click()
  await answer(page, 'We hold a valid ISO 9001:2015 certificate, attached.')
  await page.getByLabel('Evidence file').setInputFiles({
    name: `E2E ISO ${RUN}.txt`,
    mimeType: 'text/plain',
    buffer: Buffer.from('Fictional ISO 9001 certificate, valid until 2028.'),
  })
  await expect(page.getByText('Evidence uploaded.')).toBeVisible()
  await expect(page.getByRole('list', { name: 'Evidence' })).toContainText(`E2E ISO ${RUN}.txt`)
  await page.getByRole('link', { name: `E2E Compliance ${RUN}` }).click()
  await page.getByRole('tab', { name: 'Compliance' }).click()
  await table().getByRole('link', { name: 'Arabic HMI' }).click()
  await answer(page, 'Operator screens are available in English and Arabic.')
  await page.getByRole('link', { name: `E2E Compliance ${RUN}` }).click()
  await page.getByRole('tab', { name: 'Compliance' }).click()

  // Assess all (mock AI): the answer with evidence is fully compliant; the unsupported mandatory one is downgraded.
  await page.getByRole('button', { name: 'Assess all' }).click()
  await expect(page.getByRole('status', { name: 'Assessment progress' })).toContainText('2 of 2 assessed', { timeout: 60_000 })
  const iso = table().getByTestId('compliance-row').filter({ hasText: 'ISO certificate' })
  const hmi = table().getByTestId('compliance-row').filter({ hasText: 'Arabic HMI' })
  await expect(iso.getByText('Fully compliant', { exact: true })).toBeVisible()
  await expect(iso.getByText('1 linked')).toBeVisible()
  await expect(hmi.getByText('Manual check', { exact: true })).toBeVisible()
  await expect(hmi.getByText('No evidence', { exact: true })).toBeVisible()
  const stats = page.getByLabel('Compliance statistics')
  await expect(stats).toContainText('100%') // 1 fully of 1 assessable (manual check is left out)

  // Customer-facing statement from the AI suggestion; it waits for a reviewer's verification.
  await iso.getByRole('button', { name: 'Statement' }).click()
  const modal = page.getByRole('dialog', { name: /Compliance statement/ })
  await modal.getByRole('button', { name: 'Use suggestion' }).click()
  await expect(page.getByText('Statement saved. It needs verification by a reviewer.')).toBeVisible()
  await expect(iso.getByText('C · Comply')).toBeVisible()
  await expect(iso.getByText('Pending verification', { exact: true })).toBeVisible()
  await expect(iso.getByRole('button', { name: /Verify/ })).toHaveCount(0) // never by the person who set it
  await expect(stats).toContainText('0 / 1')

  // Export the Table of Compliance as Excel.
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Excel' }).click()
  const file = await download
  expect(file.suggestedFilename()).toMatch(/^Table of Compliance - E2E Compliance .*\.xlsx$/)
  await expect(page.getByText(/Exported\. 1 statement\(s\) are not verified yet\./)).toBeVisible()

  // The Assets tab lists the evidence per requirement.
  await page.getByRole('tab', { name: 'Assets' }).click()
  await expect(page.getByRole('table', { name: 'Evidence by requirement' })).toContainText(`E2E ISO ${RUN}.txt`)

  // Tenant Settings: compliance vocabularies with the house codes.
  await page.getByRole('link', { name: 'Tenant Settings' }).click()
  const vocab = page.getByRole('list', { name: 'Compliance vocabularies' })
  await expect(vocab).toContainText('YEA Table of Compliance (DES)')
  await expect(vocab).toContainText('CC = Comply with Comments')
})
