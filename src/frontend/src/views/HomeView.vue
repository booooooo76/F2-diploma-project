<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { getHealth } from '@/api/system'

type ApiState = 'checking' | 'ok' | 'unavailable'

const apiState = ref<ApiState>('checking')

const labels: Record<ApiState, string> = {
  checking: 'Перевіряємо з’єднання з сервером…',
  ok: 'Сервер працює',
  unavailable: 'Сервер недоступний',
}

onMounted(async () => {
  try {
    await getHealth()
    apiState.value = 'ok'
  } catch {
    apiState.value = 'unavailable'
  }
})
</script>

<template>
  <section class="space-y-4">
    <h1 class="text-3xl font-bold">Трекер читання з розпізнаванням книжкових полиць</h1>
    <p class="text-stone-600">
      Зараз працюють реєстрація, вхід, вибір тону сповіщень і пошук книг. Бібліотека, сесії читання,
      сканер полиці й гейміфікація з’являться на наступних етапах.
    </p>
    <p
      data-test="api-status"
      class="inline-flex items-center gap-2 rounded-full px-3 py-1 text-sm"
      :class="{
        'bg-stone-200 text-stone-700': apiState === 'checking',
        'bg-emerald-100 text-emerald-800': apiState === 'ok',
        'bg-rose-100 text-rose-800': apiState === 'unavailable',
      }"
    >
      {{ labels[apiState] }}
    </p>
  </section>
</template>
