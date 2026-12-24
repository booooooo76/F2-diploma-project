import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { LibraryEntry } from '@/api/library'
import AddToLibrary from '@/components/AddToLibrary.vue'
import LibraryView from '@/views/LibraryView.vue'

const entry: LibraryEntry = {
  id: '0190b1a2-0000-7000-8000-000000000003',
  edition: {
    id: '0190b1a2-0000-7000-8000-000000000002',
    isbn13: null,
    title: 'Тіні забутих предків',
    authors: ['Михайло Коцюбинський'],
    language: 'uk',
    pageCount: 120,
    genres: ['Художня проза'],
    coverUrl: null,
  },
  status: 'reading',
  addedAt: '2026-12-24T10:00:00Z',
  updatedAt: '2026-12-24T10:00:00Z',
  version: 3,
}

const page = (items: LibraryEntry[]) =>
  Response.json({ items, page: 1, limit: 20, total: items.length })

const failure = (status: number) =>
  new Response(JSON.stringify({ type: 'about:blank', title: 'x', status }), {
    status,
    headers: { 'content-type': 'application/problem+json' },
  })

function stubFetch(...responses: Response[]) {
  const fetchMock = vi.fn<typeof fetch>(async () => responses.shift()!)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function headersOf(call: Parameters<typeof fetch>): Record<string, string> {
  return call[1]!.headers as Record<string, string>
}

async function openLibrary() {
  const wrapper = mount(LibraryView, { global: { stubs: { RouterLink: RouterLinkStub } } })
  await flushPromises()
  return wrapper
}

describe('бібліотека', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('відкривається на вкладці «Читаю» і показує книги', async () => {
    const fetchMock = stubFetch(page([entry]))

    const wrapper = await openLibrary()

    expect(String(fetchMock.mock.calls[0]![0])).toContain('status=reading')
    expect(wrapper.get('[data-test="title"]').text()).toBe('Тіні забутих предків')
  })

  it('зміна статусу надсилає версію в If-Match і перечитує список', async () => {
    const fetchMock = stubFetch(page([entry]), Response.json({ ...entry, version: 4 }), page([]))
    const wrapper = await openLibrary()

    await wrapper.get('[data-test="status"]').setValue('finished')
    await flushPromises()

    expect(fetchMock.mock.calls[1]![1]!.method).toBe('PATCH')
    expect(headersOf(fetchMock.mock.calls[1]!)['If-Match']).toBe('"3"')
    expect(wrapper.find('[data-test="entry"]').exists()).toBe(false)
  })

  it('на 412 пояснює конфлікт і оновлює список', async () => {
    const fetchMock = stubFetch(page([entry]), failure(412), page([{ ...entry, version: 5 }]))
    const wrapper = await openLibrary()

    await wrapper.get('[data-test="status"]').setValue('finished')
    await flushPromises()

    expect(wrapper.get('[data-test="error"]').text()).toContain('в іншій вкладці')
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })

  it('«Цвинтар непрочитаного» — це записи зі статусом abandoned', async () => {
    const fetchMock = stubFetch(page([entry]), page([]))
    const wrapper = await openLibrary()

    await wrapper.get('[data-test="tab-abandoned"]').trigger('click')
    await flushPromises()

    expect(String(fetchMock.mock.calls[1]![0])).toContain('status=abandoned')
    expect(wrapper.find('[data-test="empty"]').exists()).toBe(true)
  })
})

describe('додавання з пошуку', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('повтор після збою надсилає той самий Idempotency-Key', async () => {
    const fetchMock = stubFetch(failure(503), Response.json(entry, { status: 201 }))
    const wrapper = mount(AddToLibrary, { props: { editionId: entry.edition.id } })

    await wrapper.get('[data-test="add"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-test="add"]').trigger('click')
    await flushPromises()

    const [first, second] = fetchMock.mock.calls.map((c) => headersOf(c)['Idempotency-Key'])
    expect(first).toBeTruthy()
    expect(second).toBe(first)
    expect(wrapper.find('[data-test="added"]').exists()).toBe(true)
  })

  it('на 409 повідомляє, що книга вже в бібліотеці', async () => {
    stubFetch(failure(409))
    const wrapper = mount(AddToLibrary, { props: { editionId: entry.edition.id } })

    await wrapper.get('[data-test="add"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="exists"]').exists()).toBe(true)
  })
})
