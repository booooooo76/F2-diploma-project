/** Виклики модуля catalog: пошук видань (контракт — docs/api/openapi.yaml). */

import { apiRequest } from './http'

export interface Edition {
  id: string
  /** Поле без значення сервер не надсилає. */
  isbn13?: string
  title: string
  authors: string[]
  language?: string
  pageCount?: number
  genres: string[]
  coverUrl?: string
}

/** Рядок схожий на ISBN-13 (дефіси й пробіли дозволено)? Тоді шукаємо за ISBN. */
export function asIsbn13(input: string): string | null {
  const digits = input.replace(/[\s-]/g, '')
  return /^97[89]\d{10}$/.test(digits) ? digits : null
}

export async function searchEditions(input: string, limit = 20): Promise<Edition[]> {
  const isbn = asIsbn13(input)
  const params = new URLSearchParams(isbn ? { isbn } : { q: input.trim(), limit: String(limit) })
  const result = await apiRequest<{ items: Edition[] }>(`/editions?${params}`, { auth: true })
  return result.items
}
