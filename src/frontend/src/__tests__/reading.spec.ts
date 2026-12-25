import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { LibraryEntry } from '@/api/library'
import { shiftDate, todayIn } from '@/api/reading'
import SessionForm from '@/components/SessionForm.vue'
import LibraryView from '@/views/LibraryView.vue'
import StatsView from '@/views/StatsView.vue'

const entry: LibraryEntry = {
  id: '0190b1a2-0000-7000-8000-000000000003',
  edition: {
    id: '0190b1a2-0000-7000-8000-000000000002',
    title: 'Тіні забутих предків',
    authors: ['Михайло Коцюбинський'],
    pageCount: 120,
    genres: [],
  },
  status: 'planned',
  addedAt: '2026-12-24T10:00:00Z',
  updatedAt: '2026-12-24T10:00:00Z',
  version: 1,
}

const session = {
  id: '0190b1a2-0000-7000-8000-000000000009',
  libraryEntryId: entry.id,
  sessionDate: '2026-12-25',
  durationMin: 30,
  pageFrom: 101,
  pageTo: 120,
  createdAt: '2026-12-25T10:00:00Z',
}

const library = (items: LibraryEntry[]) =>
  Response.json({ items, page: 1, limit: 20, total: items.length })

const failure = (status: number, field?: string) =>
  new Response(
    JSON.stringify({
      type: 'about:blank',
      title: 'x',
      status,
      errors: field ? [{ field, message: 'x' }] : undefined,
    }),
    { status, headers: { 'content-type': 'application/problem+json' } },
  )

function stubFetch(...responses: Response[]) {
  const fetchMock = vi.fn<typeof fetch>(async () => responses.shift()!)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

type Wrapper = ReturnType<typeof mount>

async function fillAndSave(wrapper: Wrapper, pageTo = 120) {
  await wrapper.get('[data-test="minutes"]').setValue(30)
  await wrapper.get('[data-test="page-from"]').setValue(101)
  await wrapper.get('[data-test="page-to"]').setValue(pageTo)
  await wrapper.get('[data-test="session-form"]').trigger('submit')
  await flushPromises()
}

const keyOf = (call: Parameters<typeof fetch>) =>
  (call[1]!.headers as Record<string, string>)['Idempotency-Key']

const global = { stubs: { RouterLink: RouterLinkStub } }

describe('сесія читання', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => vi.unstubAllGlobals())

  it('зберігається з картки книги і пояснює, що сталося', async () => {
    const fetchMock = stubFetch(
      library([entry]),
      Response.json(session, { status: 201 }),
      library([]),
    )
    const wrapper = mount(LibraryView, { global })
    await flushPromises()

    await wrapper.get('[data-test="log-session"]').trigger('click')
    await fillAndSave(wrapper)

    expect(JSON.parse(fetchMock.mock.calls[1]![1]!.body as string)).toEqual({
      libraryEntryId: entry.id,
      sessionDate: todayIn(undefined),
      durationMin: 30,
      pageFrom: 101,
      pageTo: 120,
    })
    const notice = wrapper.get('[data-test="notice"]').text()
    expect(notice).toContain('Сторінок: 20')
    expect(notice).toContain('«Читаю»')
    expect(notice).toContain('Дочитали?')
    expect(wrapper.find('[data-test="session-form"]').exists()).toBe(false)
  })

  it('повтор тих самих даних має той самий ключ, змінені дані — новий', async () => {
    const fetchMock = stubFetch(failure(503), failure(422, 'body.pageTo'), failure(503))
    const wrapper = mount(SessionForm, { props: { entry } })

    await fillAndSave(wrapper, 300)
    await fillAndSave(wrapper, 300)
    expect(wrapper.get('[data-test="session-error"]').text()).toContain('останню сторінку')
    await fillAndSave(wrapper, 120)

    const [first, second, third] = fetchMock.mock.calls.map(keyOf)
    expect(first).toBeTruthy()
    expect(second).toBe(first)
    expect(third).not.toBe(first)
  })
})

describe('статистика', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => vi.unstubAllGlobals())

  const stats = (from: string, to: string, pages: number) =>
    Response.json({ period: 'week', from, to, pages, minutes: 40, finishedEditions: 1 })

  it('показує тиждень і гортає на попередній', async () => {
    const monday = todayIn(undefined)
    const fetchMock = stubFetch(
      stats(monday, shiftDate(monday, 6), 25),
      stats('2026-12-14', '2026-12-20', 10),
    )
    const wrapper = mount(StatsView)
    await flushPromises()

    expect(wrapper.get('[data-test="pages"]').text()).toBe('25')
    expect(wrapper.get('[data-test="next"]').attributes('disabled')).toBeDefined()

    await wrapper.get('[data-test="previous"]').trigger('click')
    await flushPromises()

    expect(String(fetchMock.mock.calls[1]![0])).toContain(`date=${shiftDate(monday, -1)}`)
    expect(wrapper.get('[data-test="range"]').text()).toBe('14.12.2026 – 20.12.2026')
    expect(wrapper.get('[data-test="pages"]').text()).toBe('10')
  })

  it('зсув дати переходить через місяць, рік і зміну годинника', () => {
    expect(shiftDate('2027-01-01', -1)).toBe('2026-12-31')
    expect(shiftDate('2026-03-28', 2)).toBe('2026-03-30')
  })
})
