<script setup lang="ts">
/** Кнопка «Додати» в результатах пошуку. */
import { ref } from 'vue'

import { ApiError } from '@/api/http'
import { addToLibrary, STATUS_LABELS, type EntryStatus } from '@/api/library'

const props = defineProps<{ editionId: string }>()

const status = ref<EntryStatus>('planned')
const state = ref<'idle' | 'busy' | 'added' | 'exists' | 'failed'>('idle')
// Один ключ на один вибір: повторне натискання після збою мережі не створить дубля.
let key = crypto.randomUUID()

function chooseStatus(event: Event) {
  status.value = (event.target as HTMLSelectElement).value as EntryStatus
  key = crypto.randomUUID()
}

async function add() {
  state.value = 'busy'
  try {
    await addToLibrary(props.editionId, status.value, key)
    state.value = 'added'
  } catch (e) {
    state.value = e instanceof ApiError && e.status === 409 ? 'exists' : 'failed'
  }
}
</script>

<template>
  <p v-if="state === 'added'" data-test="added" class="text-sm text-emerald-700">
    Додано: {{ STATUS_LABELS[status].toLowerCase() }}
  </p>
  <p v-else-if="state === 'exists'" data-test="exists" class="text-sm text-stone-500">
    Уже в бібліотеці
  </p>
  <div v-else class="flex flex-col items-end gap-2">
    <select
      :value="status"
      aria-label="Статус"
      class="rounded-md border border-stone-300 px-2 py-1 text-sm"
      @change="chooseStatus"
    >
      <option v-for="(label, value) in STATUS_LABELS" :key="value" :value="value">
        {{ label }}
      </option>
    </select>
    <button
      type="button"
      data-test="add"
      :disabled="state === 'busy'"
      class="rounded-md bg-stone-900 px-3 py-1 text-sm font-medium text-white disabled:opacity-60"
      @click="add"
    >
      Додати
    </button>
    <p v-if="state === 'failed'" role="alert" class="text-xs text-rose-700">Не вдалося додати</p>
  </div>
</template>
