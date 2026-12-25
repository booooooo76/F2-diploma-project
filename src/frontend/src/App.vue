<script setup lang="ts">
import { watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

// Сесія завершилась під час роботи: повертаємо на вхід, а після нього — на ту саму сторінку.
watch(
  () => auth.isAuthenticated,
  (authenticated) => {
    if (!authenticated && route.meta.requiresAuth) {
      void router.push({ name: 'login', query: { redirect: route.fullPath } })
    }
  },
)
</script>

<template>
  <div class="min-h-screen bg-stone-50 text-stone-900">
    <header class="border-b border-stone-200 bg-white">
      <nav
        class="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-3"
      >
        <RouterLink to="/" class="text-xl font-semibold tracking-tight">Babelshelf</RouterLink>
        <div class="flex min-w-0 flex-wrap gap-x-4 gap-y-1 text-sm">
          <template v-if="auth.isAuthenticated">
            <RouterLink to="/library" data-test="nav-library">Бібліотека</RouterLink>
            <RouterLink to="/stats" data-test="nav-stats">Статистика</RouterLink>
            <RouterLink to="/search" data-test="nav-search">Пошук книг</RouterLink>
            <RouterLink to="/profile" data-test="nav-profile" class="max-w-48 truncate">{{
              auth.user?.email
            }}</RouterLink>
          </template>
          <template v-else>
            <RouterLink to="/login">Увійти</RouterLink>
            <RouterLink to="/register">Реєстрація</RouterLink>
          </template>
        </div>
      </nav>
    </header>
    <main class="mx-auto max-w-4xl px-4 py-8">
      <RouterView />
    </main>
  </div>
</template>
