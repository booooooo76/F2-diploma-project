<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { loginErrorMessage } from '@/api/messages'
import AuthForm from '@/components/AuthForm.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const error = ref<string | null>(null)
const busy = ref(false)

async function submit(email: string, password: string) {
  error.value = null
  busy.value = true
  try {
    await auth.login(email, password)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/profile'
    // Лише внутрішні шляхи: інакше ?redirect=https://evil.example став би відкритим редиректом.
    await router.push(
      redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : '/profile',
    )
  } catch (e) {
    error.value = loginErrorMessage(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="mx-auto max-w-sm space-y-6">
    <h1 class="text-2xl font-bold">Вхід</h1>
    <AuthForm
      submit-label="Увійти"
      password-autocomplete="current-password"
      :error="error"
      :busy="busy"
      @submit="submit"
    />
    <p class="text-sm text-stone-600">
      Ще немає облікового запису?
      <RouterLink to="/register" class="underline">Зареєструватися</RouterLink>
    </p>
  </section>
</template>
