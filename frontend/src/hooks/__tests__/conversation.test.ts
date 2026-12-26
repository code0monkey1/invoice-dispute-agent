import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../api'

afterEach(() => vi.unstubAllGlobals())

it('keeps the notice that the chat is unavailable', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
    summary: 'Saved summary', state: {}, interrupt: null, chat_notice: 'Temporarily unavailable.', status: 'unavailable',
  }))))
  const page = await api.getConversation('inv-1')
  expect(page.chat_notice).toBe('Temporarily unavailable.')
  expect(page.summary).toBe('Saved summary')
})
