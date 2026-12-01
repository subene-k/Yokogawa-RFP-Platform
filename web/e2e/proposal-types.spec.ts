/**
 * Proposal types (DES - Blending, DES - TMS, RSBM) and joint RFPs, through the real UI on the local dev stack.
 * Creates clearly-labelled fictional data (title prefix "E2E ").
 */
import { expect, test, type Page } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RUN = Date.now().toString(36)

test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from backend/.env)')

async function signIn(page: Page) {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(ADMIN_EMAIL)
  await page.getByLabel('Password').fill(ADMIN_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()
}

test('a joint Blending + RSBM RFP is created, filtered and edited', async ({ page }) => {
  const title = `E2E Joint blending and DCS ${RUN}`
  await signIn(page)
  await page.getByRole('button', { name: 'New RFP' }).first().click()
  const dialog = page.getByRole('dialog', { name: 'New RFP' })
  await dialog.getByLabel('Title').fill(title)

  // Creating without a type is refused in the form.
  await dialog.getByRole('button', { name: 'Create RFP' }).click()
  await expect(dialog.getByText('Select at least one proposal type.')).toBeVisible()

  await dialog.getByRole('checkbox', { name: 'DES - Blending' }).check()
  await dialog.getByRole('checkbox', { name: 'RSBM' }).check()
  await expect(dialog.getByText(/Joint RFP: visible to the team in each selected domain/)).toBeVisible()
  await dialog.getByRole('button', { name: 'Create RFP' }).click()

  await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
  const header = page.locator('main')
  await expect(header.getByText('DES - Blending', { exact: true }).first()).toBeVisible()
  await expect(header.getByText('RSBM', { exact: true }).first()).toBeVisible()
  const rfpUrl = page.url()

  // List: filter by proposal type.
  await page.goto('/rfps')
  await page.getByLabel('Filter by proposal type').selectOption('DES-TMS')
  await page.getByLabel('Search RFPs').fill(RUN)
  await expect(page.getByRole('link', { name: new RegExp(title) })).toHaveCount(0)
  await page.getByLabel('Filter by proposal type').selectOption('DES-BLENDING')
  await expect(page.getByRole('link', { name: new RegExp(title) })).toBeVisible()

  // Edit: switch DES - Blending to DES - TMS and drop RSBM.
  await page.goto(rfpUrl)
  await page.getByRole('button', { name: 'Edit' }).click()
  const edit = page.getByRole('dialog', { name: 'Edit RFP' })
  await edit.getByRole('checkbox', { name: 'DES - Blending' }).uncheck()
  await edit.getByRole('checkbox', { name: 'RSBM' }).uncheck()
  await edit.getByRole('button', { name: 'Save changes' }).click()
  await expect(edit.getByText('Select at least one proposal type.')).toBeVisible()
  await edit.getByRole('checkbox', { name: 'DES - TMS' }).check()
  await edit.getByRole('button', { name: 'Save changes' }).click()
  await expect(edit).toHaveCount(0)
  await expect(header.getByText('DES - TMS', { exact: true }).first()).toBeVisible()
  await expect(header.getByText('DES - Blending', { exact: true })).toHaveCount(0)
})

test('admins see the proposal type catalogue in Tenant Settings', async ({ page }) => {
  await signIn(page)
  await page.goto('/settings/tenant')
  await expect(page.getByRole('heading', { name: 'Proposal types' })).toBeVisible()
  for (const name of ['DES - Blending active', 'DES - TMS active', 'RSBM active']) {
    await expect(page.getByRole('switch', { name })).toBeChecked()
  }
})
