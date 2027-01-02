import { expect, test } from '@playwright/test'
import { film } from './film'
import { ownerToken, signIn } from './owner'

const red = 'rgb(179, 38, 30)'

test('a missed payment promise turns red and gets a follow-up to approve', async ({ browser, baseURL }) => {
  const token = ownerToken()
  const headers = { Authorization: `Bearer ${token}` }

  const invoicePage = await film(browser, baseURL, '01-missed-promise', async page => {
    await signIn(page, token)
    const created = await page.request.post('/api/invoices', {
      headers,
      data: {
        invoice_id: 'INV-21', client_name: 'Harbor Goods', client_email: 'accounts@example.test',
        invoice_amount: 1850, amount_paid: 350, days_overdue: 20, jurisdiction: 'California',
      },
    })
    expect(created.status()).toBe(200)
    const { invoice } = await created.json()
    const path = `/invoice/${encodeURIComponent(invoice.id)}`

    // The client's promise ran out yesterday.
    await page.goto(path)
    const chat = page.getByPlaceholder(/message|ask about this invoice/i)
    const yesterday = new Date(Date.now() - 24 * 60 * 60 * 1000).toISOString().slice(0, 10)
    await chat.fill(`The client promised to pay this invoice by ${yesterday}.`)
    await chat.press('Enter')
    await page.getByRole('button', { name: 'Confirm' }).click()
    await expect(page.getByText('(missed)')).toBeVisible()

    await page.goto('/')
    await expect(page.getByText(/^Promise missed/).filter({ visible: true })).toHaveCSS('color', red)
    return path
  })

  // A fresh visit, after the daily check. Twice, as a repeated run must not prepare a second email.
  await film(browser, baseURL, '02-approve-follow-up', async page => {
    for (let run = 0; run < 2; run++) {
      expect((await page.request.post('/test-only/daily-check')).status()).toBe(200)
    }
    await signIn(page, token)
    await page.goto('/')
    const row = page.getByRole('row', { name: /Harbor Goods/ })
    await expect(row.getByText('Missed promise follow-up ready for you').filter({ visible: true })).toBeVisible()
    await expect(row.getByText(/^Promise missed/).filter({ visible: true })).toHaveCSS('color', red)

    await page.goto(invoicePage)
    const draft = page.getByTestId('draft-preview')
    await expect(draft).toContainText('That date passed 1 day ago')
    await expect(draft).toContainText('The remaining balance is $1,500.00')
    await page.getByRole('button', { name: /approve & send/i }).click()
    await expect(page.getByText('Sent to accounts@example.test from your Gmail.')).toBeVisible()
    await expect(draft).toBeHidden()
  })
})
