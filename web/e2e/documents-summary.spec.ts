/** Phase 3 browser E2E: upload -> background processing -> Assets status/explainer -> Summary tab. */
import { expect, test } from '@playwright/test'

import { pdf } from './pdf'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RUN = Date.now().toString(36)

test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from backend/.env)')


test('uploaded tender is processed and summarised', async ({ page }) => {
  test.setTimeout(360_000)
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

  // Summary tab: the AI summary, the summary still being generated (the local model on a CPU takes minutes, D-089)
  // or the clear "AI is not enabled" state - never fake content.
  const summaryOrDisabled = page
    .getByRole('heading', { name: /Solicitation|AI is not enabled/ })
    .or(page.getByText(/Generating the AI summary…|Processing…|Reading tender documents…/))
    .first()
  await expect(summaryOrDisabled).toBeVisible({ timeout: 45_000 })
  if (await page.getByRole('heading', { name: 'Solicitation' }).isVisible()) {
    await expect(page.getByText(/AI-generated/)).toBeVisible()
  }

  // Assets tab: processed, with page count; AI explainer can be confirmed when present.
  await page.getByRole('tab', { name: 'Assets' }).click()
  // File explainers run on the local model (about 1-2 minutes on a CPU, D-089).
  await expect(page.getByText('Processed').first()).toBeVisible({ timeout: 240_000 })
  await expect(page.getByText(/1 page/).first()).toBeVisible()
  const confirm = page.getByRole('button', { name: 'Confirm' })
  if (await confirm.count()) {
    await confirm.first().click()
    await expect(page.getByText('Confirmed').first()).toBeVisible()
  }
})
