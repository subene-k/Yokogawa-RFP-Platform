/**
 * Phase 7 browser E2E: assignment -> notification bell -> answer and request review -> review requested
 * notification -> approval -> Assignments page progress -> reassign -> approval history -> audit viewer.
 * Fictional data only (prefix "E2E "), local dev stack only.
 */
import { expect, test, type Page } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RUN = Date.now().toString(36)
const WRITER = { email: `e2e.writer.${RUN}@example.com`, name: `E2E Writer ${RUN}`, password: `E2e-${RUN}-Writer1!` }
const OTHER = { email: `e2e.other.${RUN}@example.com`, name: `E2E Other ${RUN}`, password: `E2e-${RUN}-Other1!` }

test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from infra/docker/.env)')

async function signIn(page: Page, email: string, password: string) {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()
}

async function signOut(page: Page) {
  await page.getByRole('button', { name: 'Account menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page.getByLabel('Email address')).toBeVisible()
}

test('assignment, notifications, review request, assignments page, reassign, history and audit', async ({ page }) => {
  test.setTimeout(240_000)
  await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD)
  const h = { 'X-Requested-With': 'yrfp' }
  for (const u of [WRITER, OTHER]) {
    const r = await page.request.post('/api/v1/users', {
      headers: h,
      data: { email: u.email, displayName: u.name, role: 'team_member', domainCodes: ['DES'], password: u.password },
    })
    expect(r.status()).toBe(201)
  }
  const users = (await (await page.request.get('/api/v1/rfps/assignable-users?domain=DES')).json()) as { id: string; displayName: string }[]
  const writerId = users.find((u) => u.displayName === WRITER.name)!.id
  const otherId = users.find((u) => u.displayName === OTHER.name)!.id
  const rfp = await page.request.post('/api/v1/rfps', {
    headers: h,
    multipart: { data: JSON.stringify({ title: `E2E Collaboration ${RUN}`, proposalTypes: ['DES-TMS'], customer: 'Fictional Harbour' }) },
  })
  const rfpId = (await rfp.json()).rfp.id as string
  const sec = await page.request.post(`/api/v1/rfps/${rfpId}/sections`, {
    headers: h,
    data: { name: 'Overfill protection', requirementText: 'Overfill protection shall be SIL 2.' },
  })
  const sectionId = (await sec.json()).id as string

  // The admin assigns the writer in the UI.
  await page.goto(`/rfps/${rfpId}/sections/${sectionId}`)
  await page.getByLabel('User to assign').selectOption({ label: WRITER.name })
  await page.getByLabel('Assignee role').selectOption('contributor')
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(page.getByText('Assigned.')).toBeVisible()
  await signOut(page)

  // The writer sees the notification, opens it, answers and asks a colleague to review.
  await signIn(page, WRITER.email, WRITER.password)
  await expect(page.getByTestId('unread-count')).toHaveText('1')
  await page.getByRole('button', { name: /Notifications, 1 unread/ }).click()
  await page.getByRole('menuitem', { name: /Assigned as contributor: .*Overfill protection/ }).click()
  await expect(page.getByRole('heading', { name: 'Overfill protection' })).toBeVisible()
  await expect(page.getByTestId('unread-count')).toHaveCount(0)
  // E-mail settings (D-071): switch off comment e-mails; the choice is kept.
  await page.getByRole('button', { name: 'Notifications' }).click()
  await page.getByRole('menuitem', { name: 'E-mail settings' }).click()
  const prefs = page.getByRole('dialog', { name: 'E-mail settings' })
  await prefs.getByLabel('Someone comments on my section').uncheck()
  await prefs.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('E-mail settings saved.')).toBeVisible()
  await page.getByRole('button', { name: 'Notifications' }).click()
  await page.getByRole('menuitem', { name: 'E-mail settings' }).click()
  await expect(page.getByRole('dialog', { name: 'E-mail settings' }).getByLabel('Someone comments on my section')).not.toBeChecked()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Write answer' }).click()
  await page.getByLabel('Response text').fill('Our overfill protection is certified SIL 2 per IEC 61511.')
  await page.getByRole('button', { name: 'Save as new version' }).click()
  await expect(page.getByTestId('response-body')).toContainText('SIL 2')
  await page.getByLabel('Reviewer to ask').selectOption({ label: OTHER.name })
  await page.getByLabel('Message to the reviewer').fill('Please check the SIL level')
  await page.getByRole('button', { name: 'Request review' }).click()
  await expect(page.getByText('Review requested.')).toBeVisible()
  await page.getByRole('button', { name: 'Submit for review' }).click()
  await expect(page.locator('main').getByText('Submitted', { exact: true }).first()).toBeVisible()

  // Assignments page: the writer's own progress.
  await page.getByRole('link', { name: 'Assignments' }).click()
  await page.getByLabel('Filter by assignee').selectOption('me')
  const mine = page.getByTestId('assignment-row').filter({ hasText: `E2E Collaboration ${RUN}` })
  await expect(mine).toContainText('1 of 1 answered')
  await expect(mine.getByRole('button', { name: /Reassign/ })).toHaveCount(0) // writers cannot reassign
  await signOut(page)

  // The reviewer has the review request and approves.
  await signIn(page, OTHER.email, OTHER.password)
  await page.getByRole('button', { name: /Notifications, \d+ unread/ }).click()
  await expect(page.getByRole('menuitem', { name: /Review requested: .*Overfill protection/ }).first()).toBeVisible()
  await page.getByRole('menuitem', { name: /Review requested: .*Overfill protection/ }).first().click()
  await page.getByRole('button', { name: 'Approve section' }).click()
  await expect(page.locator('main').getByText('Approved', { exact: true }).first()).toBeVisible()
  await signOut(page)

  // Admin: Assignments page with filters, reassign the writer's work, approval history, audit viewer.
  await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD)
  await page.getByRole('link', { name: 'Assignments' }).click()
  await page.getByLabel('Filter by RFP').selectOption({ label: `E2E Collaboration ${RUN}` })
  const writerRow = page.getByTestId('assignment-row').filter({ hasText: WRITER.name })
  await expect(writerRow).toContainText('1 approved')
  await writerRow.getByRole('button', { name: `Reassign work of ${WRITER.name}` }).click()
  const dlg = page.getByRole('dialog', { name: `Reassign work of ${WRITER.name}` })
  await dlg.getByLabel('Move to').selectOption({ label: OTHER.name })
  await dlg.getByRole('button', { name: 'Reassign' }).click()
  await expect(page.getByText('1 assignment(s) moved.')).toBeVisible()
  await expect(page.getByTestId('assignment-row').filter({ hasText: WRITER.name })).toHaveCount(0)

  await page.goto(`/rfps/${rfpId}`)
  const history = page.getByRole('list', { name: 'Approval history' })
  await expect(history).toContainText('Approved')
  await expect(history).toContainText('Submitted for review')

  await page.getByRole('link', { name: 'Audit Log' }).click()
  await page.getByLabel('Filter by action').selectOption('assignments.reassigned')
  await expect(page.getByRole('table', { name: 'Audit entries' })).toContainText('assignments.reassigned')
  await page.getByRole('button', { name: 'Details' }).first().click()
  await expect(page.getByText(`"to": "${otherId}"`)).toBeVisible()
  expect(writerId).toBeTruthy()
})
