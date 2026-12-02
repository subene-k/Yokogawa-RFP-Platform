/**
 * Phase 8 browser E2E: RFP chat. Fictional data only (prefix "E2E "), local dev stack only.
 *
 * - Quick actions (unanswered / mandatory / gaps) answer from the data without AI: runs against any stack.
 * - A free question gets a cited answer: checks the mock provider's text, so it runs only with E2E_AI=mock (D-070).
 */
import { expect, test, type Page } from '@playwright/test'

import { pdf } from './pdf'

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

/** Without a tender file the RFP has exactly the two requirements created here (a file would be auto-extracted). */
async function rfpWithRequirements(page: Page, title: string, withTender = false): Promise<string> {
  const data = JSON.stringify({ title, proposalTypes: ['DES-TMS'], customer: 'Fictional Harbour' })
  const tender = { name: 'tender.pdf', mimeType: 'application/pdf', buffer: pdf('The overfill protection system shall be certified to SIL 2 per IEC 61511.') }
  const rfp = await page.request.post('/api/v1/rfps', {
    headers: h,
    multipart: withTender ? { data, files: tender } : { data },
  })
  expect(rfp.status()).toBe(201)
  const rfpId = (await rfp.json()).rfp.id as string
  for (const [name, level] of [['Overfill protection', 'mandatory'], ['Operator training', 'good_to_have']] as const) {
    const r = await page.request.post(`/api/v1/rfps/${rfpId}/sections`, {
      headers: h,
      data: { name, requirementText: `${name} shall be provided.`, requiredLevel: level },
    })
    expect(r.status()).toBe(201)
  }
  return rfpId
}

test('chat threads and quick actions from the RFP data (no AI)', async ({ page }) => {
  test.setTimeout(120_000)
  await signIn(page)
  const rfpId = await rfpWithRequirements(page, `E2E Chat ${RUN}`)
  await page.goto(`/rfps/${rfpId}?tab=chat`)
  await page.getByRole('button', { name: 'Start a chat' }).click()
  const answers = page.getByTestId('chat-answer')

  await page.getByRole('button', { name: 'Unanswered requirements' }).click()
  await expect(answers.last()).toContainText('2 requirements of 2 have no answer yet.')
  await expect(answers.last().getByRole('link', { name: /Overfill protection/ })).toBeVisible()
  await expect(answers.last()).toContainText('From the RFP data · no AI')

  await page.getByRole('button', { name: 'Mandatory requirements' }).click()
  await expect(answers.last()).toContainText('1 mandatory requirement; 1 not answered yet.')
  await page.getByRole('button', { name: 'Gaps & missing evidence' }).click()
  await expect(answers.last()).toContainText('Mandatory, not answered')

  // Thread list, rename, open a section from a result, come back, delete.
  const threads = page.getByRole('list', { name: 'Chat threads' })
  await expect(threads.getByRole('button')).toHaveCount(1)
  await expect(threads).toContainText('Which requirements are not answered yet?')
  page.once('dialog', (d) => void d.accept('E2E renamed chat'))
  await page.getByRole('button', { name: 'Rename chat' }).click()
  await expect(threads).toContainText('E2E renamed chat')
  await answers.first().getByRole('link', { name: /Operator training/ }).click()
  await expect(page.getByRole('heading', { name: 'Operator training' })).toBeVisible()
  await page.goBack()
  await threads.getByRole('button', { name: /E2E renamed chat/ }).click()
  await expect(page.getByTestId('chat-question')).toHaveCount(3)
  page.once('dialog', (d) => void d.accept())
  await page.getByRole('button', { name: 'Delete chat' }).click()
  await expect(page.getByText('No chats yet.')).toBeVisible()
})

test('free question gets a cited answer and opens the source page (mock AI)', async ({ page }) => {
  test.skip(process.env.E2E_AI !== 'mock', 'Needs the mock AI provider: set E2E_AI=mock and YRFP_GW_PROVIDER=mock')
  test.setTimeout(180_000)
  await signIn(page)
  const rfpId = await rfpWithRequirements(page, `E2E Chat AI ${RUN}`, true)
  // Wait until the tender file is parsed (pages searchable).
  await expect
    .poll(async () => ((await (await page.request.get(`/api/v1/rfps/${rfpId}`)).json()) as { files: { parseStatus: string }[] }).files[0]?.parseStatus, { timeout: 90_000 })
    .toBe('parsed')
  await page.goto(`/rfps/${rfpId}?tab=chat`)
  await page.getByRole('button', { name: 'Start a chat' }).click()
  await page.getByLabel('Your question').fill('Which SIL level is required for overfill protection?')
  await page.getByLabel('Your question').press('Enter')
  const answer = page.getByTestId('chat-answer').last()
  await expect(answer).toHaveAttribute('data-status', 'ok', { timeout: 60_000 })
  await expect(answer).toContainText('The tender states:')
  await expect(answer).toContainText('No sources — verify')
  await answer.getByRole('button', { name: /Source: tender.pdf, page 1/ }).click()
  await expect(page.getByRole('dialog', { name: /tender.pdf — page 1/ })).toContainText('SIL 2')
})
