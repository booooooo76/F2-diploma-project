/** Виклики модуля reading: сесії читання і статистика (контракт — docs/api/openapi.yaml). */

import { ApiError, apiRequest } from './http'

export interface SessionInput {
  libraryEntryId: string
  sessionDate: string
  durationMin: number
  pageFrom: number
  pageTo: number
}

export interface ReadingSession extends SessionInput {
  id: string
  createdAt: string
}

export type Period = 'day' | 'week' | 'month' | 'year'

export interface ReadingStats {
  period: Period
  from: string
  to: string
  pages: number
  minutes: number
  finishedEditions: number
}

/** Ключ створює форма: повтор із тим самим ключем не зарахує сторінки двічі. */
export function logSession(input: SessionInput, idempotencyKey: string): Promise<ReadingSession> {
  return apiRequest<ReadingSession>('/reading-sessions', {
    method: 'POST',
    body: input,
    headers: { 'Idempotency-Key': idempotencyKey },
    auth: true,
  })
}

export function getStats(period: Period, date: string): Promise<ReadingStats> {
  return apiRequest<ReadingStats>(`/stats?${new URLSearchParams({ period, date })}`, { auth: true })
}

/** Сьогоднішня дата (РРРР-ММ-ДД) у часовому поясі профілю: сервер перевіряє дату за ним. */
export function todayIn(timezone: string | undefined): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: timezone }).format(new Date())
}

/** Зсув календарної дати; полудень UTC, щоб перехід на літній час не змінив день. */
export function shiftDate(date: string, days: number): string {
  const value = new Date(`${date}T12:00:00Z`)
  value.setUTCDate(value.getUTCDate() + days)
  return value.toISOString().slice(0, 10)
}

const FIELD_MESSAGES: Record<string, string> = {
  'body.sessionDate': 'Дата має бути від 7 днів тому до сьогодні.',
  'body.durationMin': 'Тривалість — від 1 до 1440 хвилин.',
  'body.pageFrom': 'Перевірте початкову сторінку.',
  'body.pageTo': 'Перевірте останню сторінку: вона не менша за початкову і є в книзі.',
}

export function sessionErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const field = error.problem?.errors?.[0]?.field
    if (error.status === 422 && field && FIELD_MESSAGES[field]) return FIELD_MESSAGES[field]
    if (error.status === 404) return 'Цієї книги вже немає у вашій бібліотеці.'
    if (error.status === 409) return 'Книгу вже закрито. Поверніть їй статус «Читаю».'
  }
  return 'Не вдалося зберегти сесію. Спробуйте ще раз.'
}
