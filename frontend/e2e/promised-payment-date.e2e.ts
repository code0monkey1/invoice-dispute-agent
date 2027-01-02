import { expect, test } from '@playwright/test'
import { film } from './film'
import { ownerToken, signIn } from './owner'

const DAY = 24 * 60 * 60 * 1000
const iso = (date: Date) => date.toISOString().slice(0, 10)
const long = (date: Date) => date.toLocaleDateString('en-US', {
  weekday: 'long', month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC',
})

test('"by Friday" becomes a date the owner can correct and confirm to the client', async ({ browser, baseURL }) => {
  const token = ownerToken()
  // The server counts in UTC; a Friday said on a Friday means the next one.
  const today = new Date()
  const friday = new Date(today.getTime() + (((5 - today.getUTCDay() + 7) % 7) || 7) * DAY)
  const agreed = new Date(friday.getTime() + 3 * DAY)

  await film(browser, baseURL, '01-promised-payment-date', async page => {
    await signIn(page, token)
    const created = await page.request.post('/api/invoices', {
      headers: { Authorization: `Bearer ${token}` },
      data: {
        invoice_id: 'INV-55', client_name: 'Willow Studio', client_email: 'billing@example.test',
        invoice_amount: 1200, amount_paid: 0, due_date: iso(new Date(today.getTime() - 10 * DAY)), jurisdiction: 'California',
      },
    })
    expect(created.status()).toBe(200)
    const { invoice } = await created.json()

    await page.goto(`/invoice/${encodeURIComponent(invoice.id)}`)
    await expect(page.getByText('10 days', { exact: true })).toBeVisible()
    const chat = page.getByPlaceholder(/message|ask about this invoice/i)
    await chat.fill('The client replied that they will pay by Friday.')
    await chat.press('Enter')

    await expect(page.getByText(long(friday), { exact: true })).toBeVisible()
    await page.getByLabel('Payment date').fill(iso(agreed))
    await expect(page.getByText(long(agreed), { exact: true })).toBeVisible()
    await page.getByRole('checkbox', { name: /email confirming this date/i }).check()
    await page.getByRole('button', { name: 'Confirm', exact: true }).click()

    const draft = page.getByTestId('draft-preview')
    await expect(draft).toContainText(`by ${long(agreed)}`)
    await expect(page.getByText('Promised to pay', { exact: true })).toBeVisible()
    await draft.scrollIntoViewIfNeeded()
    await page.getByRole('button', { name: 'Approve & Send' }).click()

    const log = page.getByRole('heading', { name: 'Communication Log' }).locator('../..')
    await expect(log.getByText('Payment date for Invoice #INV-55')).toBeVisible()
    await log.scrollIntoViewIfNeeded()
  })
})
