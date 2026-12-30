import { expect, test } from '@playwright/test'
import { film } from './film'

test('the landing page walkthrough, scenarios, demo modal, and mobile layout work', async ({ browser, baseURL }) => {
  test.setTimeout(90_000)

  await film(browser, baseURL, '01-desktop', async page => {
    await page.goto('/')
    await expect(page.getByText('Stop chasing.')).toBeVisible()
    await expect(page.getByText('Start recovering.')).toBeVisible()

    await page.getByRole('button', { name: /Jump to step 2: Approve mail/i }).click()
    await expect(page.getByText(/The AI is drafting the email on screen/i)).toBeVisible()

    await page.getByRole('button', { name: /Last chance/i }).click()
    await expect(page.getByText(/Best for invoices 60\+ days late/i)).toBeVisible()

    const demo = page.getByRole('button', { name: /Try live demo/i }).first()
    await demo.click()
    const dialog = page.getByRole('dialog', { name: 'Try the demo' })
    await expect(dialog).toBeVisible()
    await expect(page.getByLabel('Your name')).toBeFocused()
    for (let i = 0; i < 6; i++) {
      await page.keyboard.press('Tab')
      await expect(dialog.locator(':focus')).toHaveCount(1)
    }
    await page.keyboard.press('Escape')
    await expect(dialog).not.toBeVisible()
    await expect(demo).toBeFocused()
  })

  await film(browser, baseURL, '02-phone', async page => {
    for (const width of [320, 375]) {
      await page.setViewportSize({ width, height: 812 })
      await page.goto('/')
      await page.evaluate(() => document.fonts.ready)
      await expect(page.getByText('Stop chasing.')).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
      // Neither the hero headline, CTAs, nor the walkthrough card may overflow the phone viewport.
      const maxRight = await page.evaluate(() => {
        const els = [
          document.querySelector('h2'),
          ...document.querySelectorAll('section:first-of-type button'),
          document.querySelector('.contain-layout'),
        ].filter((el): el is HTMLElement => Boolean(el))
        return Math.max(...els.map(el => Math.round(el.getBoundingClientRect().right)))
      })
      expect(maxRight).toBeLessThanOrEqual(width)
    }
  })
})
