/**
 * Phase 4 browser E2E: upload -> automatic requirement extraction (mock AI provider, D-039) -> Requirements grid ->
 * completeness check -> section detail (answer, submit; owners may self-approve) -> a second user reviews and approves ->
 * edit details / type override with audit -> bulk assign -> re-extract keeps answers.
 * Creates clearly-labelled fictional data (prefix "E2E ") on the local dev stack only.
 */
import { expect, test, type Browser, type Page } from '@playwright/test'

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'dev.admin@example.com'
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? ''
const RUN = Date.now().toString(36)
// Generated per run for a throw-away fictional test user on the local stack; not a real credential.
const REVIEWER_EMAIL = `e2e.reviewer.${RUN}@example.com`
const REVIEWER_PASSWORD = `E2e-${RUN}-Review-9x!`

// Checks the mock provider's deterministic answers (fixture texts, fixed verdicts): run with E2E_AI=mock against a
// stack started with YRFP_GW_PROVIDER=mock. Skipped against a live-AI stack (also avoids billed calls).
test.skip(process.env.E2E_AI !== 'mock', 'Needs the mock AI provider: set E2E_AI=mock and YRFP_GW_PROVIDER=mock')
test.skip(!ADMIN_PASSWORD, 'Set E2E_ADMIN_PASSWORD (dev admin password from infra/docker/.env)')

/** Fictional multi-page PDF: one text line per entry, one page per array. */
function pdf(pages: string[][]): Buffer {
  const objs: string[] = [
    '1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n',
    `2 0 obj << /Type /Pages /Kids [${pages.map((_, i) => `${4 + 2 * i} 0 R`).join(' ')}] /Count ${pages.length} >> endobj\n`,
    '3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n',
  ]
  pages.forEach((lines, i) => {
    const ops = ['BT', '/F1 11 Tf', '14 TL', '72 750 Td', ...lines.map((l) => `(${l}) Tj T*`), 'ET'].join('\n')
    objs.push(`${4 + 2 * i} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents ${5 + 2 * i} 0 R >> endobj\n`)
    objs.push(`${5 + 2 * i} 0 obj << /Length ${ops.length} >> stream\n${ops}\nendstream endobj\n`)
  })
  let body = '%PDF-1.4\n'
  const offsets: number[] = []
  for (const o of objs) {
    offsets.push(body.length)
    body += o
  }
  const xref = body.length
  body += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n` + offsets.map((o) => `${String(o).padStart(10, '0')} 00000 n \n`).join('')
  body += `trailer << /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(body, 'latin1')
}

const TENDER = pdf([
  ['1 Introduction', 'The Port Authority invites tenders for a terminal automation system.'],
  ['2 Technical Requirements', 'The Contractor shall supply five truck loading bays.', 'The system should support remote diagnostics.'],
  ['3 Quality', 'The Contractor shall hold ISO 9001 certification.', 'A site survey is required before contract award.'],
])

async function signIn(page: Page, email: string, password: string) {
  await page.goto('/login')
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /Welcome back/ })).toBeVisible()
}

async function asReviewer(browser: Browser, url: string, run: (p: Page) => Promise<void>) {
  const ctx = await browser.newContext()
  const p = await ctx.newPage()
  await signIn(p, REVIEWER_EMAIL, REVIEWER_PASSWORD)
  await p.goto(url)
  await run(p)
  await ctx.close()
}

test('requirements are extracted, answered, reviewed and re-extracted', async ({ page, browser }) => {
  test.setTimeout(180_000)
  const title = `E2E Requirements ${RUN}`
  await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD)

  // A second DES user to review (the author of an answer may not approve it).
  const created = await page.request.post('/api/v1/users', {
    headers: { 'X-Requested-With': 'yrfp' },
    data: { email: REVIEWER_EMAIL, displayName: `E2E Reviewer ${RUN}`, role: 'team_member', domainCodes: ['DES'], password: REVIEWER_PASSWORD },
  })
  expect(created.status()).toBe(201)

  await page.getByRole('button', { name: 'New RFP' }).first().click()
  const dialog = page.getByRole('dialog', { name: 'New RFP' })
  await dialog.getByLabel('Title').fill(title)
  await dialog.getByRole('checkbox', { name: 'DES - TMS' }).check()
  await dialog.locator('input[type=file]').setInputFiles([{ name: 'Fictional tender.pdf', mimeType: 'application/pdf', buffer: TENDER }])
  await dialog.getByRole('button', { name: 'Upload & create' }).click()
  await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
  const rfpUrl = page.url().split('?')[0]!

  // Requirements tab: extraction runs automatically after upload (mock provider) and the tree appears.
  await page.getByRole('tab', { name: 'Requirements' }).click()
  const table = page.getByRole('table', { name: 'RFP sections' })
  await expect(table).toBeVisible({ timeout: 90_000 })
  await expect(table.getByText('Technical Requirements')).toBeVisible()
  await expect(table.getByText('Acknowledged').first()).toBeVisible() // informational heading
  await expect(page.getByText(/sections · \d+ requirements/)).toBeVisible()
  await expect(page.getByText(/model mock\/claude-/)).toBeVisible() // tier model per profile (D-093), no billed call

  // Completeness check: the "required" sentence the extraction missed is offered; add it as a requirement.
  await page.getByRole('button', { name: 'Show them' }).click()
  const findings = page.getByRole('dialog', { name: 'Possibly missed requirements' })
  await expect(findings.getByText('A site survey is required before contract award.')).toBeVisible()
  await findings.getByRole('button', { name: 'Add as requirement' }).click()
  await expect(findings.getByText('Nothing left to review.')).toBeVisible()
  await findings.getByRole('button', { name: 'Close' }).first().click()
  await expect(table.getByText('(added manually)')).toBeVisible()

  // Section detail: write an answer, submit it; the author cannot approve it.
  await table.getByText('The Contractor shall supply five').first().click()
  await expect(page.getByRole('heading', { name: 'Requirement (from RFP)' })).toBeVisible()
  await expect(page.getByText('The Contractor shall supply five truck loading bays.')).toBeVisible()
  await page.getByRole('button', { name: 'Write answer' }).click()
  await page.getByLabel('Response text').fill('We will supply five loading bays with fictional model LB-500 arms.')
  await page.getByRole('button', { name: 'Save as new version' }).click()
  await expect(page.getByTestId('response-body')).toHaveText(/LB-500/)
  await expect(page.locator('main').getByText('Drafted', { exact: true }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Submit for review' }).click()
  await expect(page.locator('main').getByText('Submitted', { exact: true }).first()).toBeVisible()
  // The admin owns the RFP and the section, so they may approve their own answer (D-045); here a colleague reviews.
  await expect(page.getByRole('button', { name: 'Approve section' })).toBeVisible()

  // Assign the second user as reviewer, then they request changes and later approve.
  await page.getByLabel('User to assign').selectOption({ label: `E2E Reviewer ${RUN}` })
  await page.getByLabel('Assignee role').selectOption('reviewer')
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(page.getByText(`E2E Reviewer ${RUN}`).first()).toBeVisible()
  const sectionUrl = page.url()

  await asReviewer(browser, sectionUrl, async (p) => {
    await p.getByRole('button', { name: 'Request changes' }).click()
    const modal = p.getByRole('dialog', { name: 'Request changes' })
    await modal.getByLabel('What needs to change').fill('Please add the bay layout drawing reference.')
    await modal.getByRole('button', { name: 'Send' }).click()
    await expect(p.getByText('Please add the bay layout drawing reference.').first()).toBeVisible()
  })

  await page.reload()
  await expect(page.getByText('Changes were requested.')).toBeVisible()
  await page.getByRole('button', { name: 'Edit', exact: true }).click()
  await page.getByLabel('Response text').fill('Five loading bays with LB-500 arms; layout per fictional drawing D-100.')
  await page.getByRole('button', { name: 'Save as new version' }).click()
  await page.getByRole('button', { name: 'Submit for review' }).click()
  await expect(page.locator('main').getByText('Submitted', { exact: true }).first()).toBeVisible()

  await asReviewer(browser, sectionUrl, async (p) => {
    await p.getByRole('button', { name: 'Approve section' }).click()
    await expect(p.locator('main').getByText('Approved', { exact: true }).first()).toBeVisible()
  })

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Review history' })).toBeVisible()
  await expect(page.getByText(new RegExp(`by E2E Reviewer ${RUN}`)).first()).toBeVisible()
  await page.getByLabel('Version').selectOption({ index: 1 })
  await expect(page.getByTestId('response-body')).toHaveText(/LB-500 arms\.$/)

  // Edit details: a type override is applied and recorded in the activity log.
  await page.goto(rfpUrl + '?tab=requirements')
  await table.getByText('The system should support remote').first().click()
  await page.getByRole('button', { name: 'Edit details' }).click()
  const edit = page.getByRole('dialog', { name: 'Edit details' })
  await edit.getByLabel('Type').selectOption('informational')
  await edit.getByRole('button', { name: 'Save' }).click()
  await expect(page.locator('main').getByText('Acknowledged', { exact: true }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Activity' }).click()
  await expect(page.getByRole('dialog', { name: 'Activity' }).getByText('Changed type / category')).toBeVisible()
  await page.keyboard.press('Escape')

  // Grid: bulk assign the reviewer as reviewer on two leaves.
  await page.goto(rfpUrl + '?tab=requirements')
  await expect(table).toBeVisible()
  // Two leaves that have an owner (contributors and reviewers need one).
  await table.getByLabel(/^Select .* The Contractor shall hold ISO/).check()
  await table.getByLabel(/^Select .* A site survey is required/).check()
  await page.getByRole('region', { name: 'Bulk actions' }).getByRole('button', { name: 'Assign' }).click()
  const bulk = page.getByRole('dialog', { name: /Assign 2 section/ })
  await bulk.getByLabel('User').selectOption({ label: `E2E Reviewer ${RUN} (${REVIEWER_EMAIL})` })
  await bulk.getByLabel('Role').selectOption('reviewer')
  await bulk.getByRole('button', { name: 'Assign', exact: true }).click()
  await expect(page.getByText('2 section(s) assigned.')).toBeVisible()

  // Re-extract: the same tender gives no duplicates and the approved answer is kept.
  const before = await table.getByTestId('section-row').count()
  await page.getByRole('button', { name: 'Re-extract' }).click()
  await page.getByRole('dialog', { name: 'Re-extract requirements?' }).getByRole('button', { name: 'Re-extract' }).click()
  await expect(page.getByText(/Extracting requirements/)).toBeHidden({ timeout: 90_000 })
  await expect(page.getByText(/Last extraction/)).toBeVisible()
  await expect(table.getByTestId('section-row')).toHaveCount(before)
  await expect(table.getByText('Approved', { exact: true })).toBeVisible()
})
