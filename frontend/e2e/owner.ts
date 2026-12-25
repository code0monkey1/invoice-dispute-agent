import { createHmac } from 'node:crypto'
import type { Page } from '@playwright/test'

// The owner and signing secret of tests/browser_app.py, which only ever runs on localhost.
const owner = { user_id: 'browser-owner', email: 'dana@example.test' }
const secret = 'browser-test-secret-do-not-use-in-production'

export function ownerToken() {
  const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString('base64url')
  const unsigned = `${encode({ alg: 'HS256', typ: 'JWT' })}.${encode({ ...owner, exp: Math.floor(Date.now() / 1000) + 3600 })}`
  return `${unsigned}.${createHmac('sha256', secret).update(unsigned).digest('base64url')}`
}

/** Open the app already signed in as the owner. */
export async function signIn(page: Page, token: string) {
  await page.addInitScript(([token, email]) => {
    localStorage.setItem('invoicechaser_token', token)
    localStorage.setItem('invoicechaser_user', JSON.stringify({ id: 'browser-owner', email, name: 'Dana Lee' }))
  }, [token, owner.email])
}
