/**
 * Стан автентифікації (Pinia).
 *
 * accessToken зберігається лише тут, у пам’яті вкладки. Після перезавантаження сторінки
 * він зникає, і restore() отримує новий через /auth/refresh: refresh-токен лежить у
 * cookie HttpOnly, яку JavaScript не бачить, але браузер надсилає сам.
 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import * as authApi from '@/api/auth'
import type { Tone, User } from '@/api/auth'
import { ApiError, configureAuth } from '@/api/http'

/**
 * Вкладки мають спільну cookie, а refresh-токен одноразовий: два одночасні оновлення
 * сервер сприйняв би за крадіжку токена і завершив би сесію. Web Locks ставить їх у чергу.
 */
function exclusive<T>(action: () => Promise<T>): Promise<T> {
  const locks = (navigator as Partial<Navigator>).locks
  return locks ? locks.request('babelshelf-refresh', action) : action()
}

function isUnauthorized(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401
}

export const useAuthStore = defineStore('auth', () => {
  const accessToken = ref<string | null>(null)
  const user = ref<User | null>(null)
  const restored = ref(false)
  let refreshInFlight: Promise<string | null> | null = null

  const isAuthenticated = computed(() => accessToken.value !== null && user.value !== null)

  /** Одне оновлення на всі паралельні запити, що одночасно отримали 401. */
  function refreshToken(): Promise<string | null> {
    refreshInFlight ??= exclusive(authApi.refresh)
      .then((token) => (accessToken.value = token.accessToken))
      .catch((error: unknown) => {
        // Збій мережі чи сервера не завершує сесію: про її кінець каже лише 401.
        if (!isUnauthorized(error)) throw error
        accessToken.value = null
        user.value = null
        return null
      })
      .finally(() => (refreshInFlight = null))
    return refreshInFlight
  }

  configureAuth({ getToken: () => accessToken.value, refresh: refreshToken })

  async function login(email: string, password: string): Promise<void> {
    const token = await authApi.login(email, password)
    accessToken.value = token.accessToken
    user.value = await authApi.getMe()
  }

  async function register(email: string, password: string): Promise<void> {
    const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Kyiv'
    await authApi.register(email, password, timezone)
    await login(email, password)
  }

  /** Відновити сесію після перезавантаження сторінки; після збою — ще раз на наступному переході. */
  async function restore(): Promise<void> {
    if (restored.value) return
    try {
      if (await refreshToken()) user.value = await authApi.getMe()
      restored.value = true
    } catch {
      accessToken.value = null
    }
  }

  async function logout(): Promise<void> {
    try {
      await authApi.logout()
    } catch (error) {
      // 401 — сесії вже немає. Інший збій не ховаємо: cookie лишилась чинною.
      if (!isUnauthorized(error)) throw error
    }
    accessToken.value = null
    user.value = null
  }

  async function setTone(tone: Tone): Promise<void> {
    user.value = await authApi.updateMe({ tone })
  }

  return { accessToken, user, isAuthenticated, login, register, restore, logout, setTone }
})
