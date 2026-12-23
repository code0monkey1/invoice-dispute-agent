import { test, type Browser, type BrowserContextOptions, type Page } from '@playwright/test'

const viewport = { width: 1280, height: 960 }

/** Run *action* in its own browser context, saving a clip when recording evidence. */
export async function film<T>(
  browser: Browser,
  baseURL: string | undefined,
  clip: string,
  action: (page: Page) => Promise<T>,
  storageState?: BrowserContextOptions['storageState'],
) {
  const info = test.info()
  const recording = process.env.RECORD_FEATURE_EVIDENCE === '1'
  const context = await browser.newContext({
    baseURL,
    viewport,
    storageState,
    recordVideo: recording ? { dir: info.outputPath('raw-video'), size: viewport } : undefined,
  })
  const page = await context.newPage()
  const video = page.video()

  try {
    const result = await action(page)
    // Leave the asserted result on-screen long enough to read in the recording.
    if (recording) await new Promise(resolve => setTimeout(resolve, 900))
    return result
  } catch (error) {
    await info.attach(clip, { body: await page.screenshot(), contentType: 'image/png' }).catch(() => undefined)
    throw error
  } finally {
    await context.close()
    if (video) await video.saveAs(info.outputPath('clips', clip + '.webm'))
  }
}
