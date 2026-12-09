/** Повідомлення про помилки API українською для форм. */

import { ApiError } from './http'

function minutes(seconds: number | null): string {
  const value = Math.max(1, Math.ceil((seconds ?? 60) / 60))
  return `${value} хв`
}

export function loginErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Невірна адреса або пароль.'
    if (error.status === 429)
      return `Забагато спроб входу. Спробуйте через ${minutes(error.retryAfterS)}.`
  }
  return 'Не вдалося увійти. Перевірте з’єднання і спробуйте ще раз.'
}

export function registerErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return 'Ця адреса вже зареєстрована.'
    if (error.status === 429)
      return `Забагато запитів. Спробуйте через ${minutes(error.retryAfterS)}.`
    if (error.status === 422) {
      const password = error.problem?.errors?.find((e) => e.field === 'body.password')
      if (password?.message.includes('compromised'))
        return 'Цей пароль є у списках зламаних паролів. Оберіть інший.'
      if (password) return 'Пароль має містити від 12 до 128 символів.'
      return 'Перевірте правильність адреси електронної пошти.'
    }
  }
  return 'Не вдалося зареєструватися. Спробуйте ще раз.'
}
