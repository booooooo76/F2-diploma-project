<script setup lang="ts">
/** Форма сесії читання для однієї книги (UC-02). */
import { computed, reactive, ref, watch } from 'vue'

import type { LibraryEntry } from '@/api/library'
import {
  logSession,
  sessionErrorMessage,
  shiftDate,
  todayIn,
  type ReadingSession,
} from '@/api/reading'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{ entry: LibraryEntry }>()
const emit = defineEmits<{ saved: [session: ReadingSession]; cancel: [] }>()

const today = todayIn(useAuthStore().user?.timezone)
const form = reactive({
  sessionDate: today,
  durationMin: null as number | null,
  pageFrom: null as number | null,
  pageTo: null as number | null,
})
const busy = ref(false)
const error = ref<string | null>(null)

const pageHint = computed(() =>
  props.entry.edition.pageCount ? `У книзі приблизно ${props.entry.edition.pageCount} с.` : null,
)

// Один ключ на ті самі дані: повторне натискання після збою мережі не створить другу сесію.
let key = crypto.randomUUID()
watch(form, () => (key = crypto.randomUUID()))

async function save() {
  busy.value = true
  error.value = null
  try {
    const session = await logSession(
      {
        libraryEntryId: props.entry.id,
        sessionDate: form.sessionDate,
        durationMin: form.durationMin!,
        pageFrom: form.pageFrom!,
        pageTo: form.pageTo!,
      },
      key,
    )
    emit('saved', session)
  } catch (e) {
    error.value = sessionErrorMessage(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <form
    data-test="session-form"
    class="mb-4 space-y-3 rounded-lg bg-stone-100 p-4 text-sm"
    @submit.prevent="save"
  >
    <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <label class="space-y-1">
        <span>Дата</span>
        <input
          v-model="form.sessionDate"
          type="date"
          :min="shiftDate(today, -7)"
          :max="today"
          required
          data-test="date"
          class="w-full rounded-md border border-stone-300 bg-white px-2 py-1"
        />
      </label>
      <label class="space-y-1">
        <span>Хвилин</span>
        <input
          v-model.number="form.durationMin"
          type="number"
          min="1"
          max="1440"
          required
          data-test="minutes"
          class="w-full rounded-md border border-stone-300 bg-white px-2 py-1"
        />
      </label>
      <label class="space-y-1">
        <span>Зі сторінки</span>
        <input
          v-model.number="form.pageFrom"
          type="number"
          min="1"
          max="10000"
          required
          data-test="page-from"
          class="w-full rounded-md border border-stone-300 bg-white px-2 py-1"
        />
      </label>
      <label class="space-y-1">
        <span>До сторінки</span>
        <input
          v-model.number="form.pageTo"
          type="number"
          :min="form.pageFrom || 1"
          max="10000"
          required
          data-test="page-to"
          class="w-full rounded-md border border-stone-300 bg-white px-2 py-1"
        />
      </label>
    </div>
    <p v-if="pageHint" class="text-xs text-stone-500">{{ pageHint }}</p>
    <p v-if="error" data-test="session-error" role="alert" class="text-rose-700">{{ error }}</p>
    <div class="flex gap-4">
      <button
        type="submit"
        :disabled="busy"
        data-test="save-session"
        class="rounded-md bg-stone-900 px-3 py-1 font-medium text-white disabled:opacity-60"
      >
        Зберегти
      </button>
      <button type="button" class="underline" @click="emit('cancel')">Скасувати</button>
    </div>
  </form>
</template>
