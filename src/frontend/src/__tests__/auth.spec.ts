import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { configureAuth } from '@/api/http'
import { useAuthStore } from '@/stores/auth'
import LoginView from '@/views/LoginView.vue'

const user = {
  id: '0190b1a2-0000-7000-8000-000000000001',
  email: 'reader@example.com',
  role: 'reader',
  tone: 'classic',
  timezone: 'Europe/Kyiv',
  createdAt: '2026-12-10T10:00:00Z',
}

function json(body: unknown, status = 200): Response {
  return Response.json(body, { status })
}

function problem(status: number, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify({ type: 'about:blank', title: 'Error', status }), {
    status,
    headers: { 'content-type': 'application/problem+json', ...headers },
  })
}

/** Підставний fetch: відповідь за «METHOD шлях», черга відповідей на кожен ключ. */
function routeFetch(routes: Record<string, Response[]>) {
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const key = `${init?.method ?? 'GET'} ${String(input)}`
    const next = routes[key]?.shift()
    if (!next) throw new Error(`Unexpected request ${key}`)
    return next
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('сховище auth', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => {
    vi.unstubAllGlobals()
    configureAuth(null)
  })

  it('після входу тримає access-токен у пам’яті і завантажує профіль', async () => {
    const fetchMock = routeFetch({
      'POST /api/v1/auth/login': [json({ accessToken: 't1', tokenType: 'Bearer', expiresIn: 900 })],
      'GET /api/v1/me': [json(user)],
    })
    const auth = useAuthStore()

    await auth.login('reader@example.com', 'корінці на полиці 2026')

    expect(auth.isAuthenticated).toBe(true)
    expect(auth.user?.email).toBe('reader@example.com')
    const meCall = fetchMock.mock.calls[1]![1]!
    expect((meCall.headers as Record<string, string>).Authorization).toBe('Bearer t1')
    expect(localStorage.length).toBe(0)
  })

  it('на 401 один раз оновлює токен через /auth/refresh і повторює запит', async () => {
    const fetchMock = routeFetch({
      'POST /api/v1/auth/login': [
        json({ accessToken: 'old', tokenType: 'Bearer', expiresIn: 900 }),
      ],
      'GET /api/v1/me': [problem(401), json(user)],
      'POST /api/v1/auth/refresh': [
        json({ accessToken: 'new', tokenType: 'Bearer', expiresIn: 900 }),
      ],
    })
    const auth = useAuthStore()

    await auth.login('reader@example.com', 'корінці на полиці 2026')

    expect(auth.accessToken).toBe('new')
    const retried = fetchMock.mock.calls[3]![1]!
    expect((retried.headers as Record<string, string>).Authorization).toBe('Bearer new')
  })

  it('restore без чинної cookie лишає гостя неавтентифікованим', async () => {
    routeFetch({ 'POST /api/v1/auth/refresh': [problem(401)] })
    const auth = useAuthStore()

    await auth.restore()

    expect(auth.isAuthenticated).toBe(false)
  })
})

describe('LoginView', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => vi.unstubAllGlobals())

  async function mountLogin() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/login', component: LoginView },
        { path: '/profile', component: { template: '<p>profile</p>' } },
        { path: '/register', component: { template: '<p>register</p>' } },
      ],
    })
    await router.push('/login')
    return mount(LoginView, { global: { plugins: [router] } })
  }

  async function submit(wrapper: Awaited<ReturnType<typeof mountLogin>>) {
    await wrapper.get('[data-test="email"]').setValue('reader@example.com')
    await wrapper.get('[data-test="password"]').setValue('wrong password value')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
  }

  it('показує однакове повідомлення про невірні дані на 401', async () => {
    routeFetch({ 'POST /api/v1/auth/login': [problem(401)] })
    const wrapper = await mountLogin()

    await submit(wrapper)

    expect(wrapper.get('[data-test="error"]').text()).toBe('Невірна адреса або пароль.')
  })

  it('на 429 підказує, через скільки хвилин спробувати', async () => {
    routeFetch({ 'POST /api/v1/auth/login': [problem(429, { 'retry-after': '600' })] })
    const wrapper = await mountLogin()

    await submit(wrapper)

    expect(wrapper.get('[data-test="error"]').text()).toContain('через 10 хв')
  })
})

describe('збої сервера і кінець сесії', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => {
    vi.unstubAllGlobals()
    configureAuth(null)
  })

  const token = () => json({ accessToken: 't1', tokenType: 'Bearer', expiresIn: 900 })

  async function loggedIn(routes: Record<string, Response[]>) {
    routeFetch({
      'POST /api/v1/auth/login': [token()],
      ...routes,
      'GET /api/v1/me': [json(user), ...(routes['GET /api/v1/me'] ?? [])],
    })
    const auth = useAuthStore()
    await auth.login('reader@example.com', 'корінці на полиці 2026')
    return auth
  }

  it('тимчасова помилка оновлення токена не завершує сесію', async () => {
    const auth = await loggedIn({
      'PATCH /api/v1/me': [problem(401)],
      'POST /api/v1/auth/refresh': [problem(503)],
    })

    await expect(auth.setTone('ironic')).rejects.toThrow('Error')

    expect(auth.isAuthenticated).toBe(true)
  })

  it('невдалий вихід не показує, ніби сесію завершено', async () => {
    const auth = await loggedIn({ 'POST /api/v1/auth/logout': [problem(503), problem(401)] })

    await expect(auth.logout()).rejects.toThrow('Error')
    expect(auth.isAuthenticated).toBe(true)

    await auth.logout()
    expect(auth.isAuthenticated).toBe(false)
  })

  it('restore після збою сервера пробує знову', async () => {
    routeFetch({
      'POST /api/v1/auth/refresh': [problem(503), token()],
      'GET /api/v1/me': [json(user)],
    })
    const auth = useAuthStore()

    await auth.restore()
    expect(auth.isAuthenticated).toBe(false)
    await auth.restore()
    expect(auth.isAuthenticated).toBe(true)
  })

  it('оновлення токена виконується під спільним для вкладок блокуванням', async () => {
    const request = vi.fn<(name: string, action: () => Promise<unknown>) => Promise<unknown>>(
      (_: string, action: () => Promise<unknown>) => action(),
    )
    vi.stubGlobal('navigator', { locks: { request } })
    routeFetch({ 'POST /api/v1/auth/refresh': [problem(401)] })

    await useAuthStore().restore()

    expect(request).toHaveBeenCalledWith('babelshelf-refresh', expect.any(Function))
  })
})
