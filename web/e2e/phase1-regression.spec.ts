/** Browser regression for Phase 1 screens (shell, navigation, Manage Users, Tenant Settings, sign-out). */
import { expect, test } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''

test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from backend/.env)')

test.beforeEach(async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(ADMIN_EMAIL)
  await page.getByLabel('Password').fill(ADMIN_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()
})

test('navigation mirrors Emplay and every module opens its page', async ({ page }) => {
  const nav = page.getByRole('navigation', { name: 'Main navigation' })
  for (const label of ['Home', 'RFPs', 'Content Library', 'Assignments', 'Usage and Impact', 'Win-Loss Analysis',
    'Export Templates', 'RFP Eval Instructions', 'Manage Users', 'Tenant Settings', 'Tag Vocabulary', 'Audit Log']) {
    await expect(nav.getByRole('link', { name: label })).toBeVisible()
  }
  // Since Phase 10 every module is implemented: no page is "scheduled" any more.
  await nav.getByRole('link', { name: 'RFP Eval Instructions' }).click()
  await expect(page.getByRole('heading', { name: 'RFP Eval Instructions' })).toBeVisible()
  await expect(page.getByText(/Scheduled for Phase/)).toHaveCount(0)
  await page.getByRole('button', { name: 'Collapse sidebar' }).click()
  await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeVisible()
})

test('manage users shows the user table and a locked admin permission', async ({ page }) => {
  await page.goto('/settings/users')
  await expect(page.getByRole('heading', { name: 'Manage Users' })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Users' })).toContainText(ADMIN_EMAIL)
  const locked = page.getByRole('switch', { name: 'Manage Users for Admin' })
  await expect(locked).toBeDisabled()
  await expect(locked).toBeChecked()
  await page.getByLabel('Search users').fill('zz-no-such-user')
  await expect(page.getByText('No users match your search')).toBeVisible()
})

test('tenant settings validate input and save', async ({ page }) => {
  await page.goto('/settings/tenant')
  const company = page.getByLabel('Responding company')
  await expect(company).toHaveValue(/.+/)
  const original = await company.inputValue()
  await company.fill(`${original} `)
  await company.fill(original + ' Test')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByText('Tenant settings saved.')).toBeVisible()
  await company.fill(original)
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByText('Tenant settings saved.').first()).toBeVisible()
})

test('sign out returns to the sign-in page and protects routes', async ({ page }) => {
  await page.getByRole('button', { name: 'Account menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  // The sign-in form itself (the Home heading "Welcome back, …" would also match a bare heading check).
  await expect(page.getByLabel('Email address')).toBeVisible()
  await page.goto('/settings/users')
  await expect(page).toHaveURL(/\/login\?redirect=/)
})
