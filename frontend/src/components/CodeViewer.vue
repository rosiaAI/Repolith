<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { FileExcerpt } from '../api/repositories'

const props = defineProps<{
  file: FileExcerpt | null
  path: string | null
  highlight: { start_line: number; end_line: number } | null
  warning: string | null
  loading: boolean
  error: string | null
}>()

const pageSize = 160
const pageStart = ref(1)
const viewport = ref<HTMLElement | null>(null)
const lines = computed(() => {
  if (!props.file?.total_lines) return []
  const contents = props.file.text.split('\n')
  if (contents.at(-1) === '') contents.pop()
  return contents
})
const pageEnd = computed(() => Math.min(pageStart.value + pageSize - 1, lines.value.length))
const page = computed(() => lines.value.slice(pageStart.value - 1, pageEnd.value).map((text, index) => {
  const number = pageStart.value + index
  const marked = props.highlight !== null &&
    number >= props.highlight.start_line && number <= props.highlight.end_line
  return { number, text, marked }
}))

watch([() => props.file, () => props.highlight], async () => {
  pageStart.value = Math.max(1, (props.highlight?.start_line ?? 1) - 6)
  await nextTick()
  viewport.value?.querySelector('[data-highlighted="true"]')?.scrollIntoView({ block: 'nearest' })
}, { flush: 'post' })

function changePage(offset: number) {
  pageStart.value = Math.max(1, pageStart.value + offset * pageSize)
  if (viewport.value) viewport.value.scrollTop = 0
}
</script>

<template>
  <section class="panel source-panel" aria-labelledby="source-heading" :aria-busy="loading">
    <header class="source-heading">
      <div>
        <h2 id="source-heading">Исходный код</h2>
        <p v-if="path" class="source-path">{{ path }}</p>
      </div>
      <span v-if="file && highlight" class="range">
        Строки {{ highlight.start_line }}–{{ highlight.end_line }}
      </span>
    </header>

    <p v-if="loading" class="panel-message" role="status">Открываем файл…</p>
    <p v-else-if="error" class="panel-message error" role="alert">{{ error }}</p>
    <p v-else-if="!file" class="panel-message">Выберите файл в дереве или откройте результат поиска.</p>
    <template v-else>
      <p v-if="warning" class="panel-message warning">{{ warning }}</p>
      <p v-if="!lines.length" class="panel-message">Файл пуст.</p>
      <div v-else ref="viewport" class="code-viewport" tabindex="0" aria-label="Текст файла">
        <ol class="code-lines" :start="pageStart">
          <li
            v-for="line in page"
            :key="line.number"
            :data-highlighted="line.marked ? 'true' : undefined"
          >
            <span class="line-number">{{ line.number }}</span>
            <code>{{ line.text }}</code>
          </li>
        </ol>
      </div>
      <div v-if="lines.length > pageSize" class="paging">
        <button type="button" class="button secondary" :disabled="pageStart === 1" @click="changePage(-1)">
          Назад
        </button>
        <span>{{ pageStart }}–{{ pageEnd }} из {{ lines.length }}</span>
        <button type="button" class="button secondary" :disabled="pageEnd === lines.length" @click="changePage(1)">
          Дальше
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.source-panel { overflow: hidden; min-height: 18rem; }
.source-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: .6rem 1rem;
  flex-wrap: wrap;
  padding: .95rem 1.1rem;
  border-bottom: 1px solid var(--border);
}
.source-heading > div { min-width: 0; }
.source-path { color: var(--muted); font: .83rem var(--mono); overflow-wrap: anywhere; margin: .35rem 0 0; }
.range { color: var(--accent); font-size: .82rem; padding: .25rem .55rem; background: var(--active); border-radius: 6px; }
.code-viewport { max-height: 36rem; overflow: auto; background: var(--code); }
.code-viewport:focus-visible { outline-offset: -2px; }
.code-lines { list-style: none; padding: .55rem 0; margin: 0; width: max-content; min-width: 100%; font: .87rem/1.65 var(--mono); }
.code-lines li { display: grid; grid-template-columns: 4.65rem 1fr; min-height: 1.65em; border-left: 2px solid transparent; }
.code-lines li[data-highlighted="true"] { background: var(--active); border-left-color: var(--accent); }
.line-number { padding: 0 .85rem 0 .35rem; text-align: right; color: var(--muted); user-select: none; }
.code-lines code { padding-right: 1rem; white-space: pre; tab-size: 4; font: inherit; }
.paging { display: flex; justify-content: space-between; align-items: center; gap: .6rem; padding: .7rem 1rem; color: var(--muted); font-size: .84rem; }
@media (max-width: 540px) {
  .code-lines li { grid-template-columns: 2.8rem 1fr; }
  .line-number { padding-right: .55rem; }
}
</style>
