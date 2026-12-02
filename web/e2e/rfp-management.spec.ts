/**
 * Phase 2 browser E2E: real UI against the running API and database.
 * Creates clearly-labelled fictional data (title prefix "E2E ") on the local dev stack only.
 */
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

import { pdf } from './pdf'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RUN = Date.now().toString(36)
const MEMBER_EMAIL = `e2e.member.${RUN}@example.com`
const MEMBER_PASSWORD = `E2e-${RUN}-Passw0rd!`
// A real (tiny) PDF, so the test RFP is processed like a real tender instead of leaving a failed file behind.
const PDF = pdf('Fictional tender specification for terminal automation.')
const EXE = Buffer.concat([Buffer.from('MZ'), Buffer.alloc(200)])

test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from backend/.env)')

async function signIn(page: Page, email: string, password: string) {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()
}

async function api(page: Page): Promise<APIRequestContext> {
  return page.request
}

test.describe.serial('RFP management', () => {
  const title = `E2E Terminal Automation ${RUN}`
  let rfpUrl = ''

  test('admin creates an RFP with documents and sees it everywhere', async ({ page }) => {
    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD)
    // New + In Progress: with fast AI the RFP may already be extracted (In Progress) when Home is opened again.
    const tiles = async () =>
      Number(await page.locator('text=New').locator('xpath=following-sibling::div[1]').first().textContent()) +
      Number(await page.locator('text=In Progress').locator('xpath=following-sibling::div[1]').first().textContent())
    const openBefore = await tiles()

    await page.getByRole('button', { name: 'New RFP' }).first().click()
    const dialog = page.getByRole('dialog', { name: 'New RFP' })
    await dialog.getByLabel('Title').fill(title)
    await dialog.getByRole('checkbox', { name: 'DES - TMS' }).check()
    await dialog.getByLabel('Customer / issuer').fill('Fictional Port Authority')
    await dialog.getByLabel('Reference number').fill(`E2E-${RUN}`)
    await dialog.getByLabel('Tender type').selectOption('Tender')
    await dialog.locator('input[type=file]').setInputFiles([
      { name: 'Tender specification.pdf', mimeType: 'application/pdf', buffer: PDF },
      { name: 'Renamed tool.pdf', mimeType: 'application/pdf', buffer: EXE },
    ])
    await dialog.getByRole('button', { name: 'Upload & create' }).click()

    // Lands on the RFP page; the disguised executable was rejected and reported.
    await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
    await expect(page.getByText(/file\(s\) were rejected/)).toBeVisible()
    rfpUrl = page.url()
    await expect(page.getByText('Fictional Port Authority').first()).toBeVisible()

    await page.getByRole('tab', { name: 'Assets' }).click()
    await expect(page.getByText('Tender specification.pdf', { exact: true })).toBeVisible()
    await expect(page.getByText('Main (locked)')).toBeVisible()
    await expect(page.getByRole('link', { name: 'Download Renamed tool.pdf' })).toHaveCount(0)

    // Download works and is an attachment
    const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Download Tender specification.pdf' }).click()])
    expect(download.suggestedFilename()).toBe('Tender specification.pdf')

    // RFP list: search finds it
    await page.goto('/rfps')
    await page.getByLabel('Search RFPs').fill(`E2E-${RUN}`)
    await expect(page.getByRole('link', { name: new RegExp(title) })).toBeVisible()

    // Home: New tile increased and recent activity lists the RFP
    await page.goto('/')
    await expect(page.getByRole('link', { name: new RegExp(title) })).toBeVisible()
    expect(await tiles()).toBeGreaterThanOrEqual(openBefore + 1)
  })

  test('owner edits the RFP and manages files and team', async ({ page }) => {
    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD)
    await page.goto(rfpUrl)
    await page.getByRole('button', { name: 'Edit' }).click()
    const dialog = page.getByRole('dialog', { name: 'Edit RFP' })
    await dialog.getByLabel('Customer / issuer').fill('Fictional Port Authority (Rev 1)')
    await dialog.getByRole('button', { name: 'Save changes' }).click()
    await expect(page.getByText('Fictional Port Authority (Rev 1)').first()).toBeVisible()

    await page.getByRole('tab', { name: 'Assets' }).click()
    await page.getByLabel(/click to browse/i).setInputFiles([{ name: 'Addendum 1.pdf', mimeType: 'application/pdf', buffer: PDF }])
    await page.getByRole('button', { name: /^Upload/ }).click()
    await expect(page.getByText('Addendum 1.pdf')).toBeVisible()
    await page.getByLabel('Role of Addendum 1.pdf').selectOption('knowledge_base')
    await expect(page.getByLabel('Role of Addendum 1.pdf')).toHaveValue('knowledge_base')
  })

  test('team member sees only permitted data and cannot manage', async ({ page }) => {
    // Admin provisions a DES-only Team Member through the API (dev-only local password).
    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD)
    const req = await api(page)
    const created = await req.post('/api/v1/users', {
      headers: { 'X-Requested-With': 'yrfp' },
      data: { email: MEMBER_EMAIL, displayName: `E2E Member ${RUN}`, role: 'team_member', domainCodes: ['DES'], password: MEMBER_PASSWORD },
    })
    expect(created.status()).toBe(201)
    const rsbm = await req.post('/api/v1/rfps', {
      headers: { 'X-Requested-With': 'yrfp' },
      multipart: { data: JSON.stringify({ title: `E2E RSBM only ${RUN}`, businessDomain: 'RSBM' }) },
    })
    expect(rsbm.status()).toBe(201)
    const rsbmId = (await rsbm.json()).rfp.id as string
    await page.getByRole('button', { name: 'Account menu' }).click()
    await page.getByRole('menuitem', { name: 'Sign out' }).click()
    await expect(page.getByLabel('Email address')).toBeVisible()

    await signIn(page, MEMBER_EMAIL, MEMBER_PASSWORD)
    await expect(page.getByRole('button', { name: 'New RFP' })).toHaveCount(0)
    await expect(page.getByRole('navigation', { name: 'Main navigation' }).getByText('RFP Settings')).toHaveCount(0)
    await page.goto('/rfps')
    await expect(page.getByText('No RFPs yet')).toBeVisible() // not on any team yet
    await page.goto(`/rfps/${rsbmId}`)
    await expect(page.getByText('Page not found')).toBeVisible() // other domain: not found
    await page.goto('/settings/users')
    await expect(page.getByText("You don't have access to this page")).toBeVisible()
  })
})
