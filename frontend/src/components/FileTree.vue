<script setup lang="ts">
import type { FileNode, TreeNode } from '../api/repositories'

withDefaults(defineProps<{
  nodes: TreeNode[]
  selectedPath: string | null
  depth?: number
}>(), { depth: 0 })

const emit = defineEmits<{ select: [file: FileNode] }>()

const skipLabels: Record<string, string> = {
  binary_content: 'Двоичный файл',
  file_too_large: 'Слишком большой файл',
  ignored_directory: 'Служебный каталог',
  unsupported_encoding: 'Неподдерживаемая кодировка',
  unsupported_type: 'Неподдерживаемый тип',
}
</script>

<template>
  <ul class="tree">
    <li v-for="node in nodes" :key="node.path">
      <details
        v-if="node.kind === 'directory'"
        :open="depth === 0 || Boolean(selectedPath?.startsWith(node.path + '/'))"
      >
        <summary :title="node.path">{{ node.name }}</summary>
        <FileTree
          :nodes="node.children"
          :selected-path="selectedPath"
          :depth="depth + 1"
          @select="emit('select', $event)"
        />
      </details>
      <template v-else>
        <div v-if="node.status === 'skipped'" class="tree-file skipped" :title="node.path">
          <span>{{ node.name }}</span>
          <small>{{ skipLabels[node.skip_reason ?? ''] ?? 'Пропущен' }}</small>
        </div>
        <button
          v-else
          type="button"
          class="tree-file"
          :title="node.path"
          :aria-current="selectedPath === node.path ? 'true' : undefined"
          @click="emit('select', node)"
        >
          <span>{{ node.name }}</span>
        </button>
      </template>
    </li>
  </ul>
</template>

<style scoped>
.tree { list-style: none; padding: 0; margin: 0; }
.tree .tree { margin-left: .48rem; padding-left: .8rem; border-left: 1px solid var(--border); }
summary { padding: .5rem .3rem; cursor: pointer; color: var(--text); overflow-wrap: anywhere; }
summary::marker { color: var(--muted); }
.tree-file {
  display: grid;
  width: 100%;
  gap: .14rem;
  padding: .52rem .6rem;
  border: 0;
  border-radius: 6px;
  background: transparent;
  text-align: left;
  overflow-wrap: anywhere;
}
button.tree-file:hover { background: var(--raised); }
.tree-file[aria-current="true"] { color: var(--accent); background: var(--active); }
.tree-file.skipped { color: var(--muted); }
.tree-file small { font-size: .73rem; }
</style>
