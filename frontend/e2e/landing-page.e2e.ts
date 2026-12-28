import { expect, test } from '@playwright/test'
import { film } from './film'

test('the landing page stays still on a phone and works by keyboard', async ({ browser, baseURL }) => {
  // The example plays in real time, twice, on the phone sizes.
  test.setTimeout(90_000)

  await film(browser, baseURL, '01-desktop', async page => {
    await page.goto('/')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Overdue invoices, chased automatically.')
    const approve = page.getByRole('button', { name: 'Approve and send' })
    await approve.click({ timeout: 15_000 })
    await expect(page.getByText('Approved by you')).toBeVisible()

    await page.getByRole('tab', { name: /Last chance/ }).click()
    await expect(page.getByText('Final notice: invoice INV-042')).toBeVisible()
    await page.getByRole('tab', { name: 'Classic' }).click()
    await expect(page.getByRole('tab', { name: 'Classic' })).toHaveAttribute('aria-selected', 'true')

    const testimonials = page.getByRole('region', { name: 'Loved by people who hate chasing' })
    await testimonials.scrollIntoViewIfNeeded()
    await expect(testimonials.getByRole('figure')).toHaveCount(3)
    await expect(testimonials.getByText('Daniel Okafor')).toBeVisible()

    // The focus outline has to stand out from the dark closing panel.
    await page.locator('#faq summary').last().focus()
    await page.keyboard.press('Tab')
    const demo = page.locator('#final-cta').getByRole('button', { name: 'Try the demo' })
    await expect(demo).toBeFocused()
    await expect(demo).toHaveCSS('outline-color', 'rgb(255, 255, 255)')

    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog', { name: 'Try the demo' })
    await expect(page.getByLabel('Your name')).toBeFocused()
    for (let i = 0; i < 6; i++) {
      await page.keyboard.press('Tab')
      await expect(dialog.locator(':focus')).toHaveCount(1)
    }
    await page.keyboard.press('Escape')
    await expect(demo).toBeFocused()
  })

  await film(browser, baseURL, '02-phone', async page => {
    for (const width of [320, 375]) {
      await page.setViewportSize({ width, height: 812 })
      await page.goto('/')
      const next = page.locator('#how-it-works')
      const top = () => next.evaluate(el => (el as HTMLElement).offsetTop)
      await page.evaluate(() => document.fonts.ready)
      const before = await top()
      // Steps 2 to 7 add the longest rows and the first draft.
      for (let step = 2; step <= 7; step++) {
        await expect(page.getByText(`Step ${step} of 13`)).toBeVisible({ timeout: 7_000 })
        expect(await top()).toBe(before)
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
    }
  })
})
