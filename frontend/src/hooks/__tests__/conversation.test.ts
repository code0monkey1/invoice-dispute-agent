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

it('keeps the note that a draft was withdrawn, and names the action a decision is for', async () => {
  const fetch = vi.fn().mockImplementation(async () => new Response(JSON.stringify({ state: {}, interrupt: null, draft_notice: 'Withdrawn.' })))
  vi.stubGlobal('fetch', fetch)
  expect((await api.getConversation('inv-1')).draft_notice).toBe('Withdrawn.')
  await api.resume('inv-1', 'approve', 'text', 'call-1')
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ decision: 'approve', message: 'text', action_id: 'call-1' })
})
