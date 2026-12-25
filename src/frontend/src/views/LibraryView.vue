<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { ApiError } from '@/api/http'
import {
  changeStatus,
  listLibrary,
  STATUS_LABELS,
  type EntryStatus,
  type LibraryEntry,
  type LibraryPage,
} from '@/api/library'
import EditionInfo from '@/components/EditionInfo.vue'

const TABS: { status: EntryStatus; label: string; empty: string }[] = [
  { status: 'reading', label: 'Читаю', empty: 'Зараз ви нічого не читаєте.' },
  { status: 'planned', label: 'Заплановано', empty: 'Список запланованого порожній.' },
  { status: 'finished', label: 'Прочитано', empty: 'Ще немає прочитаних книг.' },
  {
    status: 'abandoned',
    label: 'Цвинтар непрочитаного',
    empty: 'Тут спокійно: жодної покинутої книги.',
  },
]

const tab = ref<EntryStatus>('reading')
const page = ref(1)
const data = ref<LibraryPage | null>(null)
const error = ref<string | null>(null)
const busyId = ref<string | null>(null)

const current = computed(() => TABS.find((t) => t.status === tab.value)!)
const pages = computed(() =>
  data.value ? Math.max(1, Math.ceil(data.value.total / data.value.limit)) : 1,
)

let latest = 0
async function load() {
  const request = ++latest
  try {
    const result = await listLibrary(tab.value, page.value)
    // Відповідь для вкладки, з якої вже пішли, не повинна затерти поточну.
    if (request === latest) data.value = result
  } catch {
    if (request === latest) error.value = 'Не вдалося завантажити бібліотеку.'
  }
}

function open(status: EntryStatus) {
  if (tab.value === status) return
  tab.value = status
  page.value = 1
  data.value = null
  error.value = null
}

async function move(entry: LibraryEntry, event: Event) {
  const select = event.target as HTMLSelectElement
  const status = select.value as EntryStatus
  error.value = null
  busyId.value = entry.id
  try {
    await changeStatus(entry, status)
  } catch (e) {
    select.value = entry.status
    error.value =
      e instanceof ApiError && e.status === 412
        ? 'Цей запис уже змінено в іншій вкладці. Список оновлено.'
        : 'Не вдалося змінити статус.'
  } finally {
    busyId.value = null
  }
  // Остання книга на сторінці перейшла в іншу вкладку — повертаємось на попередню.
  if (data.value?.items.length === 1 && page.value > 1 && !error.value) page.value -= 1
  else await load()
}

watch([tab, page], load, { immediate: true })
</script>

<template>
  <section class="space-y-6">
    <div class="flex items-center justify-between">
      <h1 class="text-2xl font-bold">Моя бібліотека</h1>
      <RouterLink to="/search" class="text-sm underline">Додати книгу</RouterLink>
    </div>

    <div class="flex flex-wrap gap-2">
      <button
        v-for="t in TABS"
        :key="t.status"
        type="button"
        :data-test="`tab-${t.status}`"
        :aria-pressed="tab === t.status"
        class="rounded-full px-3 py-1 text-sm"
        :class="tab === t.status ? 'bg-stone-900 text-white' : 'bg-stone-200 text-stone-700'"
        @click="open(t.status)"
      >
        {{ t.label }}
      </button>
    </div>

    <p v-if="error" data-test="error" role="alert" class="text-sm text-rose-700">{{ error }}</p>
    <p v-if="data && data.total === 0" data-test="empty" class="text-stone-500">
      {{ current.empty }}
    </p>

    <ul v-if="data && data.items.length" class="divide-y divide-stone-200">
      <li v-for="entry in data.items" :key="entry.id" data-test="entry">
        <EditionInfo :edition="entry.edition">
          <select
            :value="entry.status"
            :disabled="busyId === entry.id"
            data-test="status"
            aria-label="Статус"
            class="rounded-md border border-stone-300 px-2 py-1 text-sm"
            @change="move(entry, $event)"
          >
            <option v-for="(label, value) in STATUS_LABELS" :key="value" :value="value">
              {{ label }}
            </option>
          </select>
        </EditionInfo>
      </li>
    </ul>

    <div v-if="pages > 1" class="flex items-center gap-4 text-sm">
      <button
        type="button"
        :disabled="page === 1"
        class="underline disabled:opacity-40"
        @click="page--"
      >
        Назад
      </button>
      <span>{{ page }} з {{ pages }}</span>
      <button
        type="button"
        :disabled="page === pages"
        class="underline disabled:opacity-40"
        @click="page++"
      >
        Далі
      </button>
    </div>
  </section>
</template>
