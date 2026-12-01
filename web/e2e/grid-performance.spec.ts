/**
 * M05 acceptance: the Requirements grid renders 2,000 rows with expand/collapse under 1 s.
 * Needs a large fictional RFP created with backend/scripts/seed_large_tree.py; pass its id as PERF_RFP_ID.
 * Skipped when PERF_RFP_ID is not set. Local dev stack only.
 */
import { expect, test } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RFP_ID = process.env.PERF_RFP_ID ?? ''

test.skip(!ADMIN_PASSWORD || !RFP_ID, 'Set E2E_ADMIN_PASSWORD and PERF_RFP_ID')

test('2,000-row requirement grid renders and toggles under 1 s', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(ADMIN_EMAIL)
  await page.getByLabel('Password').fill(ADMIN_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()

  await page.goto(`/rfps/${RFP_ID}`)
  await expect(page.getByRole('tab', { name: 'Requirements' })).toBeVisible()
  const table = page.getByRole('table', { name: 'RFP sections' })
  const rowCount = (n: number) => expect(table).toHaveAttribute('aria-rowcount', String(n + 1), { timeout: 15_000 })

  // API time for the full tree.
  const apiStart = Date.now()
  const res = await page.request.get(`/api/v1/rfps/${RFP_ID}/sections`)
  const apiMs = Date.now() - apiStart
  expect((await res.json()).items).toHaveLength(2000)

  // Tab switch -> grid ready with 2,000 rows (data fetch + render). Only the rows in view are in the DOM.
  const t0 = Date.now()
  await page.getByRole('tab', { name: 'Requirements' }).click()
  await rowCount(2000)
  await expect(table.getByText('Fictional clause 1.1', { exact: true })).toBeVisible()
  const firstRenderMs = Date.now() - t0
  expect(await page.getByTestId('section-row').count()).toBeLessThan(200)

  // Collapse all / expand all (render only, data already loaded).
  const t1 = Date.now()
  await page.getByRole('button', { name: 'Collapse all' }).click()
  await rowCount(100)
  const collapseMs = Date.now() - t1
  const t2 = Date.now()
  await page.getByRole('button', { name: 'Expand all' }).click()
  await rowCount(2000)
  const expandMs = Date.now() - t2

  // One group toggle.
  const t3 = Date.now()
  await page.getByRole('button', { name: 'Collapse Fictional chapter 1', exact: true }).click()
  await rowCount(1981)
  const toggleMs = Date.now() - t3

  // Scrolling to the end shows the last rows.
  const t4 = Date.now()
  await table.locator('xpath=..').evaluate((el) => { el.scrollTop = el.scrollHeight })
  await expect(table.getByText('Fictional clause 100.19', { exact: true })).toBeVisible()
  const scrollMs = Date.now() - t4

  console.log(JSON.stringify({ apiMs, firstRenderMs, collapseMs, expandMs, toggleMs, scrollMs }))
  expect(collapseMs).toBeLessThan(1000)
  expect(expandMs).toBeLessThan(1000)
  expect(toggleMs).toBeLessThan(1000)
  expect(firstRenderMs).toBeLessThan(1500) // includes the API call over the network
  expect(scrollMs).toBeLessThan(1000)
})
