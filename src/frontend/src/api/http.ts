/**
 * HTTP-клієнт API.
 *
 * - Базовий префікс /api/v1 і розбір відповідей problem+json (RFC 9457) у ApiError.
 * - Access-токен додається в заголовок Authorization. Сам токен живе лише в пам’яті
 *   (сховище auth), а не в localStorage: скрипт XSS не прочитає його після перезавантаження.
 * - Якщо запит отримав 401, клієнт один раз оновлює токен через /auth/refresh
 *   (refresh-токен браузер надсилає сам у cookie HttpOnly) і повторює запит.
 */

export const API_PREFIX = '/api/v1'

export interface Problem {
  type: string
  title: string
  status: number
  detail?: string
  instance?: string
  errors?: { field: string; message: string }[]
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly problem: Problem | null,
    readonly retryAfterS: number | null = null,
  ) {
    super(problem?.detail ?? problem?.title ?? `HTTP ${status}`)
    this.name = 'ApiError'
  }
}

interface AuthHooks {
  /** Поточний access-токен або null. */
  getToken: () => string | null
  /** Оновити токен; повертає новий або null, якщо сесія завершилась. */
  refresh: () => Promise<string | null>
}

let authHooks: AuthHooks | null = null

/** Сховище auth реєструє себе тут під час старту застосунку. */
export function configureAuth(hooks: AuthHooks | null): void {
  authHooks = hooks
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: unknown
  headers?: Record<string, string>
  /** Додати access-токен і пробувати оновити його на 401. */
  auth?: boolean
}

async function toError(response: Response): Promise<ApiError> {
  const isProblem = response.headers.get('content-type')?.includes('application/problem+json')
  const retryAfter = response.headers.get('retry-after')
  return new ApiError(
    response.status,
    isProblem ? ((await response.json()) as Problem) : null,
    retryAfter ? Number(retryAfter) : null,
  )
}

async function send(
  path: string,
  options: RequestOptions,
  token: string | null,
): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json', ...options.headers }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`
  return fetch(`${API_PREFIX}${path}`, {
    method: options.method ?? 'GET',
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    credentials: 'same-origin',
  })
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const hooks = options.auth === true ? authHooks : null
  let response = await send(path, options, hooks ? hooks.getToken() : null)

  if (response.status === 401 && hooks) {
    const fresh = await hooks.refresh()
    if (fresh) response = await send(path, options, fresh)
  }
  if (!response.ok) throw await toError(response)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export function apiGet<T>(path: string, init: Omit<RequestOptions, 'method' | 'body'> = {}) {
  return apiRequest<T>(path, { ...init, method: 'GET' })
}
