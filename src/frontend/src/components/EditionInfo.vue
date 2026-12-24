<script setup lang="ts">
/** Обкладинка й опис видання; праворуч — слот для дій сторінки. */
import type { Edition } from '@/api/catalog'

defineProps<{ edition: Edition }>()
</script>

<template>
  <div class="flex gap-4 py-4">
    <img
      v-if="edition.coverUrl"
      :src="edition.coverUrl"
      alt=""
      loading="lazy"
      referrerpolicy="no-referrer"
      class="h-24 w-16 flex-none rounded object-cover"
    />
    <div v-else class="h-24 w-16 flex-none rounded bg-stone-200" />
    <div class="min-w-0 flex-1 space-y-1">
      <p class="font-medium" data-test="title">{{ edition.title }}</p>
      <p class="text-sm text-stone-600">{{ edition.authors.join(', ') || 'Автор невідомий' }}</p>
      <p class="text-xs text-stone-500">
        {{
          [
            edition.pageCount ? `${edition.pageCount} с.` : null,
            edition.isbn13 ? `ISBN ${edition.isbn13}` : null,
            edition.genres.join(', ') || null,
          ]
            .filter(Boolean)
            .join(' · ')
        }}
      </p>
    </div>
    <div class="flex-none"><slot /></div>
  </div>
</template>
