<script setup lang="ts">
/** Статистика читання за календарний період (SRS-FUN-16). */
import { computed, ref, watch } from 'vue'

import { getStats, shiftDate, todayIn, type Period, type ReadingStats } from '@/api/reading'
import { useAuthStore } from '@/stores/auth'

const PERIODS: Record<Period, string> = {
  day: 'День',
  week: 'Тиждень',
  month: 'Місяць',
  year: 'Рік',
}

const today = todayIn(useAuthStore().user?.timezone)
const period = ref<Period>('week')
const date = ref(today)
const stats = ref<ReadingStats | null>(null)
const error = ref<string | null>(null)

const range = computed(() => {
  if (!stats.value) return ''
  const format = (day: string) => day.split('-').reverse().join('.')
  const { from, to } = stats.value
  return from === to ? format(from) : `${format(from)} – ${format(to)}`
})
const isCurrent = computed(() => stats.value !== null && stats.value.to >= today)
const cards = computed(() =>
  stats.value
    ? [
        { key: 'pages', label: 'Сторінок', value: stats.value.pages },
        { key: 'minutes', label: 'Хвилин', value: stats.value.minutes },
        { key: 'finished', label: 'Завершено книг', value: stats.value.finishedEditions },
      ]
    : [],
)

let latest = 0
async function load() {
  const request = ++latest
  error.value = null
  try {
    const result = await getStats(period.value, date.value)
    // Відповідь для періоду, з якого вже пішли, не повинна затерти поточну.
    if (request === latest) stats.value = result
  } catch {
    if (request === latest) error.value = 'Не вдалося завантажити статистику.'
  }
}

function open(next: Period) {
  period.value = next
  date.value = today
}

watch([period, date], load, { immediate: true })
</script>

<template>
  <section class="space-y-6">
    <h1 class="text-2xl font-bold">Статистика читання</h1>

    <div class="flex flex-wrap gap-2">
      <button
        v-for="(label, value) in PERIODS"
        :key="value"
        type="button"
        :data-test="`period-${value}`"
        :aria-pressed="period === value"
        class="rounded-full px-3 py-1 text-sm"
        :class="period === value ? 'bg-stone-900 text-white' : 'bg-stone-200 text-stone-700'"
        @click="open(value)"
      >
        {{ label }}
      </button>
    </div>

    <p v-if="error" data-test="error" role="alert" class="text-sm text-rose-700">{{ error }}</p>

    <template v-if="stats">
      <div class="flex items-center gap-4 text-sm">
        <button
          type="button"
          data-test="previous"
          class="underline"
          @click="date = shiftDate(stats.from, -1)"
        >
          Раніше
        </button>
        <span data-test="range">{{ range }}</span>
        <button
          type="button"
          data-test="next"
          :disabled="isCurrent"
          class="underline disabled:opacity-40"
          @click="date = shiftDate(stats.to, 1)"
        >
          Пізніше
        </button>
      </div>

      <dl class="grid grid-cols-3 gap-4">
        <div
          v-for="card in cards"
          :key="card.key"
          class="rounded-lg border border-stone-200 bg-white p-4"
        >
          <dt class="text-sm text-stone-500">{{ card.label }}</dt>
          <dd class="text-3xl font-semibold" :data-test="card.key">{{ card.value }}</dd>
        </div>
      </dl>
    </template>
  </section>
</template>
