/** Phase 10 in the browser: RFP Eval Instructions, bid / no-bid scorecard, outcome details, Win-Loss and Usage dashboards.
 * Fictional data only. The scorecard needs the "Deal review" feature, which this spec switches on. The AI suggestion is
 * exercised only against the mock provider (E2E_AI=mock); on the live stack it would wait for the local model. */
import { expect, test, type Page } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const MOCK_AI = process.env.E2E_AI === 'mock'
const RUN = Date.now().toString(36)
const h = { 'X-Requested-With': 'yrfp' }

test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from backend/.env)')

async function signIn(page: Page) {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(ADMIN_EMAIL)
  await page.getByLabel('Password').fill(ADMIN_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()
}

test('eval instructions: weights must total 100 and each save is a new version', async ({ page }) => {
  await signIn(page)
  await page.goto('/settings/eval-instructions')
  await expect(page.getByRole('heading', { name: 'RFP Eval Instructions' })).toBeVisible()
  const domain = page.getByLabel('Criteria for business domain')
  if (await domain.isVisible()) await domain.selectOption('DES')
  const total = page.getByRole('status', { name: 'Weights total' })
  await expect(total).toHaveText('Total 100%')
  const firstWeight = page.getByLabel('Weight %').first()
  const original = await firstWeight.inputValue()
  await firstWeight.fill(String(Number(original) + 5))
  await expect(total).not.toHaveText('Total 100%')
  await expect(page.getByRole('button', { name: 'Save as new version' })).toBeDisabled()
  await firstWeight.fill(original)
  await expect(total).toHaveText('Total 100%')
  await page.getByLabel('Change note').fill(`E2E check ${RUN}`)
  await page.getByRole('button', { name: 'Save as new version' }).click()
  await expect(page.getByText(/Saved as version \d+\./)).toBeVisible()
  await expect(page.getByRole('list', { name: 'Criteria versions' })).toContainText(`E2E check ${RUN}`)
})

test('scorecard, outcome details and the dashboards', async ({ page }) => {
  test.setTimeout(180_000)
  await signIn(page)
  const flags = await page.request.patch('/api/v1/settings/tenant', { headers: h, data: { featureFlags: { dealReview: true } } })
  expect(flags.ok()).toBeTruthy()
  const created = await page.request.post('/api/v1/rfps', {
    headers: h,
    multipart: { data: JSON.stringify({ title: `E2E Win-Loss ${RUN}`, proposalTypes: ['DES-TMS'], customer: 'Fictional Harbour Authority' }) },
  })
  expect(created.status()).toBe(201)
  const rfpId = (await created.json()).rfp.id as string
  // One approved answer, so the RFP reaches "approved" and can be marked as submitted (D-018).
  const sec = await page.request.post(`/api/v1/rfps/${rfpId}/sections`, { headers: h, data: { name: 'Tank gauging', requirementText: 'Radar gauging on all tanks.' } })
  const sid = (await sec.json()).id as string
  expect((await page.request.post(`/api/v1/sections/${sid}/responses`, { headers: h, data: { body: 'Radar gauges on every tank.' } })).status()).toBe(201)
  expect((await page.request.post(`/api/v1/sections/${sid}/submit`, { headers: h })).status()).toBe(200)
  expect((await page.request.post(`/api/v1/sections/${sid}/approve`, { headers: h, data: {} })).status()).toBe(200)

  // Score two pillars by hand, decide to bid.
  await page.goto(`/rfps/${rfpId}`)
  await expect(page.getByText('Bid / no-bid')).toBeVisible()
  await expect(page.getByLabel('Bid-fit score')).toHaveText('—')
  await page.getByRole('button', { name: 'Score', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Bid / no-bid scorecard' })
  const scores = dialog.getByLabel(/^Score for /)
  await scores.nth(0).fill('8')
  await scores.nth(1).fill('6')
  await dialog.getByLabel('Decision', { exact: true }).selectOption('bid')
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Scorecard saved.')).toBeVisible()
  await expect(page.getByLabel('Bid-fit score')).not.toHaveText('—')
  await expect(page.getByRole('list', { name: 'Score per criterion' })).toBeVisible()
  if (MOCK_AI) {
    await page.getByRole('button', { name: 'Suggest with AI' }).click()
    await expect(page.getByText('AI suggested scores for the pillars nobody scored yet.')).toBeVisible({ timeout: 60_000 })
    await expect(page.getByText(/Some scores were suggested by AI/)).toBeVisible()
  }

  // Submit, then record a loss with structured details.
  await page.getByRole('button', { name: 'Mark as submitted' }).click()
  await expect(page.getByText('Marked as submitted to the buyer.')).toBeVisible()
  await page.getByRole('button', { name: 'Record outcome' }).click()
  const outcome = page.getByRole('dialog', { name: 'Record outcome' })
  await outcome.getByLabel('Outcome').selectOption('lost')
  await outcome.getByLabel('Main reason').selectOption('price')
  await outcome.getByLabel('Competitor').fill(`Rival ${RUN}`)
  await outcome.getByLabel('Our price position').selectOption('higher')
  await outcome.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Outcome recorded.')).toBeVisible()
  await expect(page.getByText(`Price · Competitor: Rival ${RUN} · Price: Higher than winner`)).toBeVisible()

  // Win-Loss shows the loss, its reason and competitor.
  await page.goto('/dashboard/win-loss')
  await expect(page.getByRole('heading', { name: 'Win-Loss Analysis' })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Recent outcomes' })).toContainText(`E2E Win-Loss ${RUN}`)
  await expect(page.getByRole('table', { name: 'By competitor' })).toContainText(`Rival ${RUN}`)
  await expect(page.getByRole('list', { name: 'Loss reasons' })).toContainText('Price')

  // Usage and Impact counts the new RFP.
  await page.goto('/dashboard/usage')
  await expect(page.getByRole('heading', { name: 'Usage and Impact' })).toBeVisible()
  await expect(page.getByRole('list', { name: 'RFPs by status' })).toContainText('Submitted')
})
