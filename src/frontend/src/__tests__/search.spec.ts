import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { asIsbn13 } from '@/api/catalog'
import SearchView from '@/views/SearchView.vue'

const edition = {
  id: '0190b1a2-0000-7000-8000-000000000002',
  isbn13: '9780306406157',
  title: 'Тіні забутих предків',
  authors: ['Михайло Коцюбинський'],
  language: 'uk',
  pageCount: 120,
  genres: ['Fiction'],
  coverUrl: null,
}

function stubFetch(response: Response) {
  const fetchMock = vi.fn<typeof fetch>(async () => response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function searchFor(text: string) {
  const wrapper = mount(SearchView)
  await wrapper.get('[data-test="query"]').setValue(text)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  return wrapper
}

describe('пошук книг', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('розпізнає ISBN-13 з дефісами', () => {
    expect(asIsbn13('978-0-306-40615-7')).toBe('9780306406157')
    expect(asIsbn13('Кобзар')).toBeNull()
  })

  it('текстовий запит іде параметром q і показує результати', async () => {
    const fetchMock = stubFetch(Response.json({ items: [edition] }))

    const wrapper = await searchFor('тіні забутих')

    expect(String(fetchMock.mock.calls[0]![0])).toBe(
      '/api/v1/editions?q=%D1%82%D1%96%D0%BD%D1%96+%D0%B7%D0%B0%D0%B1%D1%83%D1%82%D0%B8%D1%85&limit=20',
    )
    expect(wrapper.get('[data-test="title"]').text()).toBe('Тіні забутих предків')
  })

  it('ISBN іде параметром isbn', async () => {
    const fetchMock = stubFetch(Response.json({ items: [] }))

    const wrapper = await searchFor('978 0306406157')

    expect(String(fetchMock.mock.calls[0]![0])).toBe('/api/v1/editions?isbn=9780306406157')
    expect(wrapper.find('[data-test="empty"]').exists()).toBe(true)
  })

  it('на 503 пояснює, що каталоги недоступні', async () => {
    stubFetch(
      new Response(JSON.stringify({ type: 'about:blank', title: 'x', status: 503 }), {
        status: 503,
        headers: { 'content-type': 'application/problem+json' },
      }),
    )

    const wrapper = await searchFor('тіні')

    expect(wrapper.get('[data-test="error"]').text()).toContain('недоступні')
  })
})
