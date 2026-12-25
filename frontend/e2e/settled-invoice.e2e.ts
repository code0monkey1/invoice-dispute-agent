import { expect, test } from '@playwright/test'
import { film } from './film'
import { ownerToken, signIn } from './owner'

test('a settled invoice shows no balance, and settling is not logged as an email', async ({ browser, baseURL }) => {
  const token = ownerToken()

  await film(browser, baseURL, '01-settle-invoice', async page => {
    await signIn(page, token)
    const created = await page.request.post('/api/invoices', {
      headers: { Authorization: `Bearer ${token}` },
      data: {
        invoice_id: 'INV-8', client_name: 'Maple Studio', client_email: 'accounts@example.test',
        invoice_amount: 1200, amount_paid: 0, days_overdue: 10, jurisdiction: 'California',
      },
    })
    expect(created.status()).toBe(200)
    const { invoice } = await created.json()

    await page.goto(`/invoice/${encodeURIComponent(invoice.id)}`)
    await page.getByRole('button', { name: 'Mark as settled' }).click()
    await page.getByRole('button', { name: 'Yes, settled' }).click()

    const amount = (label: string) => page.locator('dl > div').filter({ has: page.getByText(label, { exact: true }) }).locator('dd')
    await expect(amount('Paid')).toHaveText('$1,200.00')
    await expect(amount('Balance')).toHaveText('$0.00')

    const log = page.getByRole('heading', { name: 'Communication Log' }).locator('../..')
    await expect(log.getByText('Internal note')).toBeVisible()
    await expect(log.getByText('Marked as settled')).toBeVisible()
    await expect(log.getByText('📤')).toHaveCount(0)
    await log.scrollIntoViewIfNeeded()
  })

  await film(browser, baseURL, '02-dashboard', async page => {
    await signIn(page, token)
    await page.goto('/dashboard')
    const row = page.getByRole('row', { name: /INV-8/ })
    await expect(row.getByText('$0.00')).toBeVisible()
    await expect(row.getByText('$1,200.00 paid')).toBeVisible()
  })
})
