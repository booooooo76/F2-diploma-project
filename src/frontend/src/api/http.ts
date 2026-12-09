/** HTTP-клієнт API: базовий префікс і розбір відповідей problem+json (RFC 9457). */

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
  ) {
    super(problem?.detail ?? problem?.title ?? `HTTP ${status}`)
    this.name = 'ApiError'
  }
}

export async function apiGet<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_PREFIX}${path}`, {
    ...init,
    headers: { Accept: 'application/json', ...init?.headers },
  })
  if (!response.ok) {
    const isProblem = response.headers.get('content-type')?.includes('application/problem+json')
    throw new ApiError(response.status, isProblem ? ((await response.json()) as Problem) : null)
  }
  return (await response.json()) as T
}
