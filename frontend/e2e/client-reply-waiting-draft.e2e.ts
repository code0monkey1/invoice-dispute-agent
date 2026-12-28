import { expect, test } from '@playwright/test'
import { film } from './film'
import { ownerToken, signIn } from './owner'

test('a client reply withdraws a waiting draft only when it makes the draft outdated', async ({ browser, baseURL }) => {
  const token = ownerToken()
  const headers = { Authorization: `Bearer ${token}` }

  await film(browser, baseURL, '01-client-replies', async page => {
    await signIn(page, token)
    const created = await page.request.post('/api/invoices', {
      headers,
      data: {
        invoice_id: 'INV-12', client_name: 'Cedar Studio', client_email: 'accounts@example.test',
        invoice_amount: 1200, amount_paid: 0, days_overdue: 20, jurisdiction: 'California',
      },
    })
    expect(created.status()).toBe(200)
    const { invoice } = await created.json()
    const clientReplies = async (text: string) => {
      const sent = await page.request.post('/test/client-reply', { data: { invoice_id: invoice.id, text } })
      expect(sent.status()).toBe(200)
      await page.clock.fastForward(31_000) // the open page checks for replies every 30 seconds
    }

    await page.clock.install()
    await page.goto(`/invoice/${encodeURIComponent(invoice.id)}`)
    const chat = page.getByPlaceholder(/message|ask about this invoice/i)
    await chat.fill('Draft a polite reminder for this invoice.')
    await chat.press('Enter')
    const approve = page.getByRole('button', { name: 'Approve & Send' })
    await expect(approve).toBeVisible()

    await clientReplies('Thanks, got it.')
    await expect(approve).toBeVisible()
    await expect(page.getByRole('complementary', { name: 'Client replies' })).toContainText('Thanks, got it.')
    await page.getByRole('complementary', { name: 'Client replies' }).scrollIntoViewIfNeeded()

    await clientReplies('Hi, we have paid the full amount today.')
    const note = page.getByText('Your Polite Reminder draft was withdrawn because the client says they have paid.').first()
    await expect(note).toBeVisible()
    await expect(approve).toBeHidden()
    await expect(page.getByText('Mark Invoice as Paid')).toBeVisible()
    await note.scrollIntoViewIfNeeded()
  })
})
