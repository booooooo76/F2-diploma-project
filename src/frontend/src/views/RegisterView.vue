<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { registerErrorMessage } from '@/api/messages'
import AuthForm from '@/components/AuthForm.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const error = ref<string | null>(null)
const busy = ref(false)

async function submit(email: string, password: string) {
  error.value = null
  busy.value = true
  try {
    await auth.register(email, password)
    await router.push('/profile')
  } catch (e) {
    error.value = registerErrorMessage(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="mx-auto max-w-sm space-y-6">
    <h1 class="text-2xl font-bold">Реєстрація</h1>
    <AuthForm
      submit-label="Створити обліковий запис"
      password-autocomplete="new-password"
      password-hint="Від 12 символів. Найкраще — фраза з кількох слів."
      :error="error"
      :busy="busy"
      @submit="submit"
    />
    <p class="text-xs text-stone-500">
      Натискаючи кнопку, ви підтверджуєте ознайомлення з
      <RouterLink to="/privacy" class="underline" data-test="privacy"
        >повідомленням про обробку персональних даних</RouterLink
      >.
    </p>
    <p class="text-sm text-stone-600">
      Уже є обліковий запис? <RouterLink to="/login" class="underline">Увійти</RouterLink>
    </p>
  </section>
</template>
