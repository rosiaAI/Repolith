<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { checkHealth } from './api/health'

const status = ref('Проверяем подключение…')

onMounted(async () => {
  try {
    if (await checkHealth()) {
      status.value = 'API и база данных доступны'
      return
    }
  } catch {
    // The browser may fail to reach the proxy while the stack starts.
  }
  status.value = 'API или база данных недоступны'
})
</script>

<template>
  <main>
    <h1>Repolith</h1>
    <p>Анализ программных репозиториев</p>
    <p role="status">{{ status }}</p>
  </main>
</template>

<style scoped>
main {
  max-width: 42rem;
  margin: 4rem auto;
  padding: 0 1.5rem;
  font-family: system-ui, sans-serif;
}
</style>
