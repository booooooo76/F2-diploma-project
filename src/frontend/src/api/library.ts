/** Виклики модуля library: особиста бібліотека (контракт — docs/api/openapi.yaml). */

import type { Edition } from './catalog'
import { apiRequest } from './http'

export type EntryStatus = 'planned' | 'reading' | 'finished' | 'abandoned'

export interface LibraryEntry {
  id: string
  edition: Edition
  status: EntryStatus
  addedAt: string
  updatedAt: string
  version: number
}

export interface LibraryPage {
  items: LibraryEntry[]
  page: number
  limit: number
  total: number
}

export const STATUS_LABELS: Record<EntryStatus, string> = {
  planned: 'Заплановано',
  reading: 'Читаю',
  finished: 'Прочитано',
  abandoned: 'Покинуто',
}

export function listLibrary(status: EntryStatus, page = 1, limit = 20): Promise<LibraryPage> {
  const params = new URLSearchParams({ status, page: String(page), limit: String(limit) })
  return apiRequest<LibraryPage>(`/library?${params}`, { auth: true })
}

/**
 * Ключ ідемпотентності створює той, хто викликає: якщо відповідь загубилась, повторний
 * запит із тим самим ключем не додасть книгу вдруге, а поверне первинну відповідь.
 */
export function addToLibrary(
  editionId: string,
  status: EntryStatus,
  idempotencyKey: string,
): Promise<LibraryEntry> {
  return apiRequest<LibraryEntry>('/library', {
    method: 'POST',
    body: { editionId, status },
    headers: { 'Idempotency-Key': idempotencyKey },
    auth: true,
  })
}

/** If-Match: сервер відхилить зміну (412), якщо запис уже змінили в іншій вкладці. */
export function changeStatus(entry: LibraryEntry, status: EntryStatus): Promise<LibraryEntry> {
  return apiRequest<LibraryEntry>(`/library/${entry.id}`, {
    method: 'PATCH',
    body: { status },
    headers: { 'If-Match': `"${entry.version}"` },
    auth: true,
  })
}
