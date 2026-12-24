<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import type { Tone } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const saving = ref(false)
const error = ref<string | null>(null)

const tones: { value: Tone; label: string; example: string }[] = [
  { value: 'classic', label: 'Класичний', example: 'Вітаємо! 7 днів поспіль — так тримати!' },
  { value: 'ironic', label: 'Іронічний', example: '7 днів поспіль. Книжки вже щось підозрюють.' },
]

async function chooseTone(tone: Tone) {
  saving.value = true
  error.value = null
  try {
    await auth.setTone(tone)
  } catch {
    error.value = 'Не вдалося зберегти тон.'
  } finally {
    saving.value = false
  }
}

async function logout() {
  error.value = null
  try {
    await auth.logout()
  } catch {
    error.value = 'Не вдалося вийти: сервер не відповідає. Спробуйте ще раз.'
    return
  }
  await router.push('/login')
}
</script>

<template>
  <section v-if="auth.user" class="space-y-6">
    <div class="flex items-center justify-between">
      <h1 class="text-2xl font-bold">Профіль</h1>
      <button data-test="logout" class="text-sm underline" @click="logout">Вийти</button>
    </div>
    <p v-if="error" data-test="error" role="alert" class="text-sm text-rose-700">{{ error }}</p>
    <dl class="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
      <dt class="text-stone-500">Пошта</dt>
      <dd data-test="user-email">{{ auth.user.email }}</dd>
      <dt class="text-stone-500">Часовий пояс</dt>
      <dd>{{ auth.user.timezone }}</dd>
    </dl>
    <fieldset class="space-y-2">
      <legend class="font-medium">Тон сповіщень</legend>
      <label
        v-for="tone in tones"
        :key="tone.value"
        class="flex cursor-pointer gap-3 rounded-md border p-3"
        :class="auth.user.tone === tone.value ? 'border-stone-900' : 'border-stone-200'"
      >
        <input
          type="radio"
          name="tone"
          :value="tone.value"
          :checked="auth.user.tone === tone.value"
          :disabled="saving"
          :data-test="`tone-${tone.value}`"
          @change="chooseTone(tone.value)"
        />
        <span>
          <span class="block font-medium">{{ tone.label }}</span>
          <span class="block text-sm text-stone-500">«{{ tone.example }}»</span>
        </span>
      </label>
    </fieldset>
  </section>
</template>
