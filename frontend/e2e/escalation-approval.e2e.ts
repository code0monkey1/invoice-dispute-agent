import { expect, test } from '@playwright/test'
import { film } from './film'
import { ownerToken, signIn } from './owner'

test('the agent asks before it moves an invoice to the next level', async ({ browser, baseURL }) => {
  const token = ownerToken()
  const headers = { Authorization: `Bearer ${token}` }

  await film(browser, baseURL, '01-confirm-escalation', async page => {
    await signIn(page, token)
    const created = await page.request.post('/api/invoices', {
      headers,
      data: {
        invoice_id: 'INV-9', client_name: 'Cedar Studio', client_email: 'accounts@example.test',
        invoice_amount: 1200, amount_paid: 0, days_overdue: 20, jurisdiction: 'California',
      },
    })
    expect(created.status()).toBe(200)
    const { invoice } = await created.json()
    const savedLevel = async () => {
      const invoices = await (await page.request.get('/api/invoices', { headers })).json()
      return invoices.find((i: { id: string }) => i.id === invoice.id).escalation_level
    }

    await page.goto(`/invoice/${encodeURIComponent(invoice.id)}`)
    const chat = page.getByPlaceholder(/message|ask about this invoice/i)
    await chat.fill('Escalate this invoice to the next level.')
    await chat.press('Enter')

    await expect(page.getByText('Escalate Dispute')).toBeVisible()
    await expect(page.getByText('Level: Friendly to Formal')).toBeVisible()
    expect(await savedLevel()).toBe(1)

    await page.getByRole('button', { name: 'Confirm' }).click()
    await expect(page.getByText('Escalate Dispute')).toBeHidden()
    await expect.poll(savedLevel).toBe(2)
  })
})
