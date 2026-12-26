import { expect, test, type Page } from '@playwright/test'
import { film } from './film'

const number = 'inv-1'

async function enterDemo(page: Page, owner: string) {
  await page.goto('/')
  await page.getByRole('button', { name: 'Try the demo', exact: true }).first().click()
  await page.getByRole('textbox', { name: 'Your name' }).fill(owner)
  await page.getByRole('button', { name: 'Start the demo' }).click()
  await expect(page).toHaveURL(/\/dashboard$/)
}

async function submitInvoice(page: Page, client: string, expectedStatus: number) {
  await page.getByRole('button', { name: 'Chase an invoice', exact: true }).first().click()
  await page.getByLabel('Invoice ID').fill(number)
  await page.getByLabel('Client Name').fill(client)
  await page.getByLabel('Client Email').fill('billing@example.test')
  await page.getByLabel('Invoice total ($)').fill('1200')
  await page.getByLabel('Due date').fill('2026-12-01')
  await page.getByLabel('Client location (for legal notices)').fill('California')

  const [response] = await Promise.all([
    page.waitForResponse(response => (
      new URL(response.url()).pathname === '/api/invoices' && response.request().method() === 'POST'
    )),
    page.getByRole('button', { name: 'Start chasing' }).click(),
  ])
  expect(response.status()).toBe(expectedStatus)
}

async function verifyInvoice(page: Page, client: string, otherClient: string) {
  await page.goto('/dashboard')
  await expect(page.getByText(client, { exact: true })).toBeVisible()
  await expect(page.getByText(otherClient, { exact: true })).toHaveCount(0)
  // A reload can render from the app's persistent cache. Check the owner-scoped API as well.
  const response = await page.request.get('/api/invoices')
  expect(response.ok()).toBe(true)
  expect(await response.json()).toEqual([expect.objectContaining({ invoice_id: number, client_name: client })])
}

test('invoice numbers are unique per owner', async ({ browser, baseURL }) => {
  const alice = await film(browser, baseURL, '01-alice-creates', async page => {
    await enterDemo(page, 'Alice')
    await submitInvoice(page, 'Willow Studio', 200)
    await expect(page).toHaveURL(/\/invoice\//)
    await verifyInvoice(page, 'Willow Studio', 'Cedar Studio')
    return page.context().storageState()
  })

  const ben = await film(browser, baseURL, '02-ben-creates', async page => {
    await enterDemo(page, 'Ben')
    await submitInvoice(page, 'Cedar Studio', 200)
    await expect(page).toHaveURL(/\/invoice\//)
    await verifyInvoice(page, 'Cedar Studio', 'Willow Studio')
    return page.context().storageState()
  })

  await film(browser, baseURL, '03-alice-retries', async page => {
    await verifyInvoice(page, 'Willow Studio', 'Cedar Studio')
    await submitInvoice(page, 'Replacement Studio', 409)
    await expect(page.getByRole('alert')).toHaveText("Invoice 'inv-1' already exists")
    if (process.env.RECORD_FEATURE_EVIDENCE === '1') await new Promise(resolve => setTimeout(resolve, 900))
    await page.getByRole('button', { name: 'Close', exact: true }).click()
    await verifyInvoice(page, 'Willow Studio', 'Replacement Studio')
  }, alice)

  await film(browser, baseURL, '04-ben-verifies', page => verifyInvoice(page, 'Cedar Studio', 'Willow Studio'), ben)
})
