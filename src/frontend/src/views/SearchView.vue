<script setup lang="ts">
import { ref } from 'vue'

import { searchEditions, type Edition } from '@/api/catalog'
import { ApiError } from '@/api/http'

const query = ref('')
const results = ref<Edition[] | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)

function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 503) return 'Каталоги книг зараз недоступні. Спробуйте за хвилину.'
    if (e.status === 429) return 'Забагато запитів. Зачекайте трохи.'
    if (e.status === 422) return 'Введіть щонайменше 2 символи або коректний ISBN-13.'
  }
  return 'Не вдалося виконати пошук.'
}

async function search() {
  if (query.value.trim().length < 2) {
    error.value = 'Введіть щонайменше 2 символи.'
    return
  }
  error.value = null
  busy.value = true
  try {
    results.value = await searchEditions(query.value)
  } catch (e) {
    results.value = null
    error.value = errorMessage(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="space-y-6">
    <h1 class="text-2xl font-bold">Пошук книг</h1>
    <form class="flex gap-2" @submit.prevent="search">
      <input
        v-model="query"
        data-test="query"
        type="search"
        placeholder="Назва, автор або ISBN"
        maxlength="200"
        class="flex-1 rounded-md border border-stone-300 px-3 py-2 focus:border-stone-500 focus:outline-none"
      />
      <button
        type="submit"
        :disabled="busy"
        class="rounded-md bg-stone-900 px-4 py-2 font-medium text-white disabled:opacity-60"
      >
        {{ busy ? 'Шукаємо…' : 'Знайти' }}
      </button>
    </form>

    <p v-if="error" data-test="error" role="alert" class="text-sm text-rose-700">{{ error }}</p>
    <p v-else-if="results && results.length === 0" data-test="empty" class="text-stone-500">
      Нічого не знайдено.
    </p>

    <ul v-if="results && results.length" class="divide-y divide-stone-200" data-test="results">
      <li v-for="edition in results" :key="edition.id" class="flex gap-4 py-4">
        <img
          v-if="edition.coverUrl"
          :src="edition.coverUrl"
          alt=""
          loading="lazy"
          referrerpolicy="no-referrer"
          class="h-24 w-16 flex-none rounded object-cover"
        />
        <div v-else class="h-24 w-16 flex-none rounded bg-stone-200" />
        <div class="space-y-1">
          <p class="font-medium" data-test="title">{{ edition.title }}</p>
          <p class="text-sm text-stone-600">
            {{ edition.authors.join(', ') || 'Автор невідомий' }}
          </p>
          <p class="text-xs text-stone-500">
            <span v-if="edition.pageCount">{{ edition.pageCount }} с.</span>
            <span v-if="edition.isbn13"> · ISBN {{ edition.isbn13 }}</span>
            <span v-if="edition.genres.length"> · {{ edition.genres.join(', ') }}</span>
          </p>
        </div>
      </li>
    </ul>
  </section>
</template>
