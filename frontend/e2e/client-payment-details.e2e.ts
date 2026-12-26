import { createHmac } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'
import { film } from './film'
import { ownerToken, signIn } from './owner'

// Emails and the signing secret are the ones in tests/browser_app.py.
const secret = Buffer.from('YnJvd3Nlci10ZXN0LXdlYmhvb2stc2VjcmV0', 'base64')

async function clientReplies(page: Page, replyToken: string, emailId: string) {
  const body = JSON.stringify({
    type: 'email.received',
    data: { email_id: emailId, from: 'Maple Studio <accounts@example.test>', to: [`inv-${replyToken}@inbound.example.test`], subject: 'Re: Your invoice' },
  })
  const time = String(Math.floor(Date.now() / 1000))
  const signature = createHmac('sha256', secret).update(`msg.${time}.${body}`).digest('base64')
  const response = await page.request.post('/api/email/inbound', {
    headers: { 'content-type': 'application/json', 'svix-id': 'msg', 'svix-timestamp': time, 'svix-signature': `v1,${signature}` },
    data: body,
  })
  expect(await response.json()).toMatchObject({ status: 'stored' })
}

async function createInvoice(page: Page, token: string, number: string) {
  const created = await page.request.post('/api/invoices', {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      invoice_id: number, client_name: 'Maple Studio', client_email: 'accounts@example.test',
      invoice_amount: 1200, amount_paid: 0, days_overdue: 10, jurisdiction: 'California',
    },
  })
  expect(created.status()).toBe(200)
  return `/invoice/${encodeURIComponent((await created.json()).invoice.id)}`
}

const amount = (page: Page, label: string) =>
  page.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) }).locator('dd')

test('a client receipt is evidence, and only the owner settles the invoice', async ({ browser, baseURL }) => {
  const token = ownerToken()

  await film(browser, baseURL, '01-receipt-in-email', async page => {
    await signIn(page, token)
    const invoice = await createInvoice(page, token, 'INV-31')
    await clientReplies(page, 'inv31', 'client-sends-a-receipt')

    await page.goto('/dashboard')
    const waiting = page.getByRole('listitem').filter({ hasText: 'INV-31' })
    await expect(waiting.getByText('Payment details to check')).toBeVisible()
    await waiting.getByRole('link', { name: 'Review' }).click()
    await expect(page).toHaveURL(invoice)

    const card = page.getByRole('region', { name: "The client's payment details match this invoice" })
    await expect(card.getByText('The amount, $1,200.00, is exactly what is owed.')).toBeVisible()
    await expect(card.getByText('Transaction reference: FT-58120.')).toBeVisible()
    await expect(amount(page, 'Balance')).toHaveText('$1,200.00')
    await card.getByRole('button', { name: 'I received it, mark as settled' }).scrollIntoViewIfNeeded()

    await page.context().route('https://files.example.test/**', route => route.fulfill({ body: 'the receipt' }))
    const opened = page.context().waitForEvent('page')
    await card.getByRole('button', { name: 'Open bank-receipt.pdf' }).click()
    const receipt = await opened
    await receipt.waitForURL('https://files.example.test/bank-receipt.pdf')
    await receipt.close()

    await card.getByRole('button', { name: 'I received it, mark as settled' }).click()
    await expect(amount(page, 'Balance')).toHaveText('$0.00')
    await expect(page.getByText('You settled the invoice on this')).toBeVisible()
    await expect(card).toHaveCount(0)

    await page.getByRole('button', { name: 'Undo, not settled' }).click()
    await expect(amount(page, 'Balance')).toHaveText('$1,200.00')
    await expect(page.getByText('You settled on this, then undid it')).toBeVisible()
  })

  await film(browser, baseURL, '02-part-payment-without-a-pdf', async page => {
    await signIn(page, token)
    const invoice = await createInvoice(page, token, 'INV-32')
    await clientReplies(page, 'inv32', 'client-paid-a-part')
    await page.goto(invoice)

    const card = page.getByRole('region', { name: "The client's details show a part payment of $400.00" })
    await expect(card.getByText('which is $800.00 less than what is owed')).toBeVisible()
    await card.getByRole('button', { name: 'I received it, record $400.00' }).click()
    await expect(amount(page, 'Paid')).toHaveText('$400.00')
    await expect(amount(page, 'Balance')).toHaveText('$800.00')
    await expect(page.getByText('You recorded this part payment')).toBeVisible()
  })
})
