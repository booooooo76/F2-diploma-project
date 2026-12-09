import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import HomeView from '@/views/HomeView.vue'

function mockFetch(response: Response) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response))
}

describe('HomeView', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('показує, що сервер працює, коли /health повертає 200', async () => {
    mockFetch(Response.json({ status: 'ok' }))

    const wrapper = mount(HomeView)
    await flushPromises()

    expect(fetch).toHaveBeenCalledWith('/api/v1/health', expect.anything())
    expect(wrapper.get('[data-test="api-status"]').text()).toBe('Сервер працює')
  })

  it('показує недоступність сервера, коли /health повертає 503', async () => {
    mockFetch(
      new Response(
        JSON.stringify({ type: 'about:blank', title: 'Service Unavailable', status: 503 }),
        {
          status: 503,
          headers: { 'content-type': 'application/problem+json' },
        },
      ),
    )

    const wrapper = mount(HomeView)
    await flushPromises()

    expect(wrapper.get('[data-test="api-status"]').text()).toBe('Сервер недоступний')
  })
})
