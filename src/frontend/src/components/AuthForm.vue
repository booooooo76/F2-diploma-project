<script setup lang="ts">
/** Спільна форма входу й реєстрації: адреса, пароль, кнопка, повідомлення про помилку. */
import { ref } from 'vue'

const props = defineProps<{
  submitLabel: string
  passwordAutocomplete: 'current-password' | 'new-password'
  passwordHint?: string
  error: string | null
  busy: boolean
}>()

const emit = defineEmits<{ submit: [email: string, password: string] }>()

const email = ref('')
const password = ref('')
</script>

<template>
  <form class="space-y-4" novalidate @submit.prevent="emit('submit', email, password)">
    <label class="block space-y-1">
      <span class="text-sm font-medium">Електронна пошта</span>
      <input
        v-model="email"
        data-test="email"
        type="email"
        autocomplete="email"
        required
        class="w-full rounded-md border border-stone-300 px-3 py-2 focus:border-stone-500 focus:outline-none"
      />
    </label>
    <label class="block space-y-1">
      <span class="text-sm font-medium">Пароль</span>
      <input
        v-model="password"
        data-test="password"
        type="password"
        :autocomplete="props.passwordAutocomplete"
        required
        class="w-full rounded-md border border-stone-300 px-3 py-2 focus:border-stone-500 focus:outline-none"
      />
      <span v-if="props.passwordHint" class="text-xs text-stone-500">{{ props.passwordHint }}</span>
    </label>
    <p v-if="props.error" data-test="error" role="alert" class="text-sm text-rose-700">
      {{ props.error }}
    </p>
    <button
      type="submit"
      :disabled="props.busy"
      class="w-full rounded-md bg-stone-900 px-4 py-2 font-medium text-white disabled:opacity-60"
    >
      {{ props.submitLabel }}
    </button>
  </form>
</template>
