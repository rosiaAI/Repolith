<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import CodeViewer from '../components/CodeViewer.vue'
import FileTree from '../components/FileTree.vue'
import {
  readFile, readTree, searchRepository, uploadRepository,
  type FileExcerpt, type FileNode, type RepositoryTree, type SearchHit,
} from '../api/repositories'

interface SelectedFile {
  file_id: string
  path: string
  highlight: Pick<SearchHit, 'start_line' | 'end_line'> | null
}

const name = ref('')
const archive = ref<File | null>(null)
const repository = ref<{ name: string; snapshotId: string } | null>(null)
const tree = ref<RepositoryTree | null>(null)
const query = ref('')
const submittedQuery = ref('')
const results = ref<SearchHit[] | null>(null)
const selected = ref<SelectedFile | null>(null)
const file = ref<FileExcerpt | null>(null)
const uploadError = ref<string | null>(null)
const treeError = ref<string | null>(null)
const searchError = ref<string | null>(null)
const fileError = ref<string | null>(null)
const uploading = ref(false)
const loadingTree = ref(false)
const searching = ref(false)
const loadingFile = ref(false)
const requests: Partial<Record<'upload' | 'tree' | 'search' | 'file', AbortController>> = {}

const warning = computed(() => {
  const fileId = selected.value?.file_id
  if (!fileId) return null
  const pending = [...(tree.value?.tree ?? [])]
  while (pending.length) {
    const node = pending.pop()
    if (node?.kind === 'directory') pending.push(...node.children)
    if (node?.kind === 'file' && node.file_id === fileId) {
      return node.parse_warning
    }
  }
  return null
})

function startRequest(kind: keyof typeof requests) {
  requests[kind]?.abort()
  const controller = new AbortController()
  requests[kind] = controller
  return controller.signal
}

function message(error: unknown) {
  return error instanceof Error ? error.message : 'Не удалось выполнить запрос.'
}

onBeforeUnmount(() => Object.values(requests).forEach((controller) => controller.abort()))

function chooseArchive(event: Event) {
  const input = event.target as HTMLInputElement
  archive.value = input.files?.[0] ?? null
  uploadError.value = null
  if (archive.value && !name.value.trim()) {
    name.value = archive.value.name.replace(/\.zip$/i, '').slice(0, 200)
  }
}

async function loadTree() {
  if (!repository.value) return
  const signal = startRequest('tree')
  loadingTree.value = true
  treeError.value = null
  try {
    const data = await readTree(repository.value.snapshotId, signal)
    if (!signal.aborted) tree.value = data
  } catch (error) {
    if (!signal.aborted) treeError.value = message(error)
  } finally {
    if (!signal.aborted) loadingTree.value = false
  }
}

async function upload() {
  const projectName = name.value.trim()
  if (uploading.value || !archive.value || !projectName) return
  const signal = startRequest('upload')
  uploadError.value = null
  uploading.value = true

  try {
    const imported = await uploadRepository(projectName, archive.value, signal)
    if (signal.aborted) return

    requests.search?.abort()
    requests.file?.abort()
    repository.value = { name: projectName, snapshotId: imported.snapshot_id }
    tree.value = null
    query.value = ''
    submittedQuery.value = ''
    results.value = null
    searchError.value = null
    searching.value = false
    selected.value = null
    file.value = null
    fileError.value = null
    loadingFile.value = false
    await loadTree()
  } catch (error) {
    if (!signal.aborted) uploadError.value = message(error)
  } finally {
    if (!signal.aborted) uploading.value = false
  }
}

async function search() {
  const term = query.value.trim()
  if (!repository.value || !term) return
  const signal = startRequest('search')
  submittedQuery.value = term
  results.value = null
  searchError.value = null
  searching.value = true

  try {
    const data = await searchRepository(repository.value.snapshotId, term, signal)
    if (!signal.aborted) results.value = data.results
  } catch (error) {
    if (!signal.aborted) searchError.value = message(error)
  } finally {
    if (!signal.aborted) searching.value = false
  }
}

async function openFile(target: SelectedFile) {
  if (!repository.value) return
  const signal = startRequest('file')
  selected.value = target
  file.value = null
  fileError.value = null
  loadingFile.value = true

  try {
    const data = await readFile(repository.value.snapshotId, target.file_id, signal)
    if (!signal.aborted) file.value = data
  } catch (error) {
    if (!signal.aborted) fileError.value = message(error)
  } finally {
    if (!signal.aborted) loadingFile.value = false
  }
}

function selectFile(node: FileNode) {
  return openFile({ file_id: node.file_id, path: node.path, highlight: null })
}

function selectResult(hit: SearchHit) {
  return openFile({ file_id: hit.file_id, path: hit.path, highlight: hit })
}
</script>

<template>
  <main class="workspace">
    <h1>Анализ репозитория</h1>

    <section class="panel upload-panel" aria-labelledby="upload-heading">
      <h2 id="upload-heading">Загрузка репозитория</h2>
      <form class="upload-form" @submit.prevent="upload">
        <div class="field">
          <label for="project-name">Название проекта</label>
          <input id="project-name" v-model="name" maxlength="200" required :disabled="uploading">
        </div>
        <div class="field">
          <label for="archive">ZIP-архив</label>
          <div class="file-picker" :class="{ disabled: uploading }">
            <input
              id="archive" type="file" accept=".zip,application/zip" required
              aria-describedby="archive-name" :disabled="uploading" @change="chooseArchive"
            >
            <span class="file-picker-action" aria-hidden="true">Выбрать файл</span>
            <span id="archive-name" class="archive-name" :title="archive?.name">
              {{ archive?.name ?? 'Файл не выбран' }}
            </span>
          </div>
        </div>
        <button class="button primary" :disabled="uploading || !archive || !name.trim()">
          {{ uploading ? 'Загружаем…' : 'Загрузить ZIP' }}
        </button>
      </form>
      <p v-if="uploadError" class="message error" role="alert">{{ uploadError }}</p>
      <p v-else-if="uploading" class="message" role="status">Загружаем и разбираем файлы…</p>
    </section>

    <div class="work-area">
      <aside class="panel files-panel" aria-labelledby="files-heading" :aria-busy="loadingTree">
        <header class="files-heading">
          <h2 id="files-heading">Файлы</h2>
          <p v-if="repository" class="project-name">{{ repository.name }}</p>
          <p v-if="tree" class="file-counts">
            Доступно: {{ tree.available_count }} · Пропущено: {{ tree.skipped_count }}
          </p>
        </header>
        <div class="files-content">
          <p v-if="loadingTree" class="message" role="status">Загружаем дерево…</p>
          <template v-else-if="treeError">
            <p class="message error" role="alert">{{ treeError }}</p>
            <button type="button" class="button secondary" @click="loadTree">Повторить загрузку дерева</button>
          </template>
          <p v-else-if="!tree" class="message">Загрузите ZIP-архив, чтобы увидеть файлы.</p>
          <p v-else-if="!tree.tree.length" class="message">В архиве нет файлов.</p>
          <FileTree v-else :nodes="tree.tree" :selected-path="selected?.path ?? null" @select="selectFile" />
        </div>
      </aside>

      <div class="main-pane">
        <section class="panel search-panel" aria-labelledby="search-heading" :aria-busy="searching">
          <h2 id="search-heading">Поиск по коду</h2>
          <form class="search-form" @submit.prevent="search">
            <input
              v-model="query" type="search" aria-label="Запрос по коду" maxlength="200"
              placeholder="Имя функции или слова из кода" :disabled="!repository"
            >
            <button class="button primary" :disabled="!repository || !query.trim() || searching">
              {{ searching ? 'Ищем…' : 'Найти' }}
            </button>
          </form>
          <p v-if="searching" class="message" role="status">Ищем фрагменты…</p>
          <p v-else-if="searchError" class="message error" role="alert">{{ searchError }}</p>
          <p v-else-if="results?.length === 0" class="message" role="status">
            По запросу «{{ submittedQuery }}» ничего не найдено.
          </p>
          <ul v-else-if="results" class="search-results" aria-label="Результаты поиска">
            <li v-for="hit in results" :key="hit.chunk_id">
              <button type="button" @click="selectResult(hit)">
                <strong>{{ hit.symbol ?? hit.path }}</strong>
                <span><template v-if="hit.symbol">{{ hit.path }} · </template>строки {{ hit.start_line }}–{{ hit.end_line }}</span>
              </button>
            </li>
          </ul>
        </section>

        <CodeViewer
          :file="file"
          :path="selected?.path ?? null"
          :highlight="selected?.highlight ?? null"
          :warning="warning"
          :loading="loadingFile"
          :error="fileError"
        />
      </div>
    </div>
  </main>
</template>

<style scoped>
.workspace { width: min(100% - 2.5rem, 86rem); margin: clamp(1.35rem, 3vw, 2.65rem) auto 3rem; }
h1 { margin: 0 0 1.15rem; font-size: clamp(1.55rem, 3vw, 2.1rem); letter-spacing: -.035em; }
.upload-panel, .search-panel { padding: .95rem 1.1rem; }
.upload-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.5fr) auto;
  align-items: end;
  gap: .75rem;
  margin-top: .75rem;
}
.field { display: grid; min-width: 0; gap: .34rem; }
.field label { color: var(--muted); font-size: .84rem; }
.file-picker {
  position: relative;
  display: flex;
  min-width: 0;
  min-height: 2.55rem;
  align-items: center;
  gap: .55rem;
  padding: .25rem .4rem;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--code);
}
.file-picker:focus-within { outline: 2px solid var(--accent); outline-offset: 3px; }
.file-picker.disabled { opacity: .63; }
.file-picker input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
}
.file-picker-action {
  flex: none;
  color: var(--text);
  background: var(--raised);
  border-radius: 5px;
  padding: .31rem .6rem;
  font-size: .86rem;
}
.archive-name { min-width: 0; color: var(--muted); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-size: .86rem; }
.work-area { display: grid; grid-template-columns: minmax(14rem, 19rem) minmax(0, 1fr); align-items: start; gap: .9rem; margin-top: .9rem; }
.files-panel { min-height: 16rem; }
.files-heading { padding: .95rem 1.1rem; border-bottom: 1px solid var(--border); }
.project-name { font-weight: 600; margin: .55rem 0 0; overflow-wrap: anywhere; }
.file-counts { color: var(--muted); font-size: .8rem; margin: .3rem 0 0; }
.files-content { padding: .5rem .65rem; max-height: 40rem; overflow: auto; }
.files-content > .message { margin: .45rem .45rem .65rem; }
.files-content > .button { margin: .15rem .45rem .55rem; }
.main-pane { display: grid; min-width: 0; gap: .9rem; }
.search-form { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: .65rem; margin-top: .75rem; }
.search-results { list-style: none; padding: 0; margin: .8rem 0 0; }
.search-results li + li { border-top: 1px solid var(--border); }
.search-results button {
  display: grid;
  gap: .24rem;
  width: 100%;
  padding: .6rem .45rem;
  border: 0;
  border-radius: 5px;
  text-align: left;
  background: transparent;
  overflow-wrap: anywhere;
}
.search-results button:hover { background: var(--raised); }
.search-results strong { color: var(--accent); font: 600 .89rem var(--mono); }
.search-results span { color: var(--muted); font-size: .8rem; }
@media (max-width: 760px) {
  .workspace { width: calc(100% - 1.4rem); }
  .work-area { grid-template-columns: minmax(0, 1fr); }
  .files-panel { min-height: 0; }
  .files-content { max-height: 16rem; }
}
@media (max-width: 540px) {
  .upload-form { grid-template-columns: minmax(0, 1fr); }
}
</style>
