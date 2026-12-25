import { createHmac } from 'node:crypto'
import { expect, test } from '@playwright/test'
import { film } from './film'

// The owner and signing secret of tests/browser_app.py, which only ever runs on localhost.
const owner = { user_id: 'browser-owner', email: 'dana@example.test' }
const secret = 'browser-test-secret-do-not-use-in-production'

function ownerToken() {
  const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString('base64url')
  const unsigned = `${encode({ alg: 'HS256', typ: 'JWT' })}.${encode({ ...owner, exp: Math.floor(Date.now() / 1000) + 3600 })}`
  return `${unsigned}.${createHmac('sha256', secret).update(unsigned).digest('base64url')}`
}

test('a reminder is signed once and shows in the communication log', async ({ browser, baseURL }) => {
  const token = ownerToken()

  const visit = await film(browser, baseURL, '01-send-reminder', async page => {
    await page.addInitScript(([token, email]) => {
      localStorage.setItem('invoicechaser_token', token)
      localStorage.setItem('invoicechaser_user', JSON.stringify({ id: 'browser-owner', email, name: 'Dana Lee' }))
    }, [token, owner.email])

    const created = await page.request.post('/api/invoices', {
      headers: { Authorization: `Bearer ${token}` },
      data: {
        invoice_id: 'INV-7', client_name: 'Willow Studio', client_email: 'billing@example.test',
        invoice_amount: 1200, amount_paid: 0, days_overdue: 10, jurisdiction: 'California',
      },
    })
    expect(created.status()).toBe(200)
    const { invoice } = await created.json()

    await page.goto(`/invoice/${encodeURIComponent(invoice.id)}`)
    await expect(page.getByText('Communications will appear here as you approve drafts.')).toBeVisible()
    const chat = page.getByPlaceholder(/message|ask about this invoice/i)
    await chat.fill('Draft a friendly payment reminder email for this invoice.')
    await chat.press('Enter')

    const approve = page.getByRole('button', { name: 'Approve & Send' })
    await expect(approve).toBeVisible()
    // The draft closes with the name once, then the email address.
    const text = await page.locator('main').innerText()
    const signature = text.slice(text.indexOf('Best regards,'), text.indexOf('Approve & Send'))
    expect(signature.match(/Dana Lee/g)).toHaveLength(1)

    await approve.click()
    const log = page.getByRole('heading', { name: 'Communication Log' }).locator('../..')
    await expect(log.getByText('Friendly Reminder - Invoice #INV-7 Payment')).toBeVisible()
    await log.scrollIntoViewIfNeeded()

    return { state: await page.context().storageState(), url: page.url() }
  })

  // A new visit starts with no cached page data, and never opens the conversation history.
  await film(browser, baseURL, '02-new-visit', async page => {
    await page.goto(visit.url)
    const log = page.getByRole('heading', { name: 'Communication Log' }).locator('../..')
    await expect(log.getByText('Friendly Reminder - Invoice #INV-7 Payment')).toBeVisible()
    await log.scrollIntoViewIfNeeded()
  }, visit.state)
})
