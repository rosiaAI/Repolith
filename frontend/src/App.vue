<script setup lang="ts">
import RepositoryWorkspace from './views/RepositoryWorkspace.vue'
</script>

<template>
  <header class="app-header">
    <div class="brand">
      <span class="brand-mark" aria-hidden="true">R</span>
      <span>Repolith</span>
    </div>
  </header>
  <RepositoryWorkspace />
</template>

<style>
:root {
  color-scheme: dark;
  --page: #10161f;
  --surface: #19212d;
  --raised: #263345;
  --code: #131b26;
  --border: #354156;
  --text: #ebf1f8;
  --muted: #a7b6c8;
  --accent: #85eed9;
  --active: #1b3d42;
  --danger: #ffaaa7;
  --warning: #f3d288;
  --mono: "Cascadia Code", Consolas, monospace;
  font: 1rem/1.45 system-ui, sans-serif;
  color: var(--text);
  background: var(--page);
}
*, *::before, *::after { box-sizing: border-box; }
body { margin: 0; min-width: 20rem; }
button, input { font: inherit; }
button { color: inherit; cursor: pointer; }
:disabled { cursor: not-allowed; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
h2 { font-size: 1.04rem; font-weight: 650; margin: 0; }
.app-header { background: var(--code); border-bottom: 1px solid var(--border); }
.brand {
  display: flex;
  align-items: center;
  gap: .65rem;
  margin: auto;
  width: min(100% - 2.5rem, 86rem);
  padding: .8rem 0;
  font-size: 1.06rem;
  font-weight: 700;
  letter-spacing: -.025em;
}
.brand-mark {
  display: grid;
  place-items: center;
  width: 1.85rem;
  height: 1.85rem;
  border: 1px solid #3b847b;
  border-radius: 6px;
  color: var(--accent);
  background: var(--active);
  font: 700 .94rem var(--mono);
}
.panel { min-width: 0; border: 1px solid var(--border); border-radius: 10px; background: var(--surface); }
input {
  min-width: 0;
  width: 100%;
  min-height: 2.55rem;
  padding: .52rem .7rem;
  color: var(--text);
  background: var(--code);
  border: 1px solid var(--border);
  border-radius: 6px;
}
input::placeholder { color: var(--muted); }
input:disabled { opacity: .63; }
.button {
  min-height: 2.55rem;
  padding: .47rem .85rem;
  border: 1px solid transparent;
  border-radius: 6px;
  font-weight: 650;
}
.button.primary { background: var(--accent); color: #12282a; }
.button.primary:hover:not(:disabled) { background: #b0f6e8; }
.button.secondary { background: var(--raised); border-color: var(--border); }
.button.secondary:hover:not(:disabled) { border-color: var(--muted); }
.button:disabled { opacity: .55; }
.message, .panel-message { color: var(--muted); font-size: .88rem; margin: .75rem 0 0; }
.panel-message { margin: 0; padding: 1rem 1.1rem; }
.error { color: var(--danger); }
.warning { color: var(--warning); }
@media (max-width: 760px) {
  .brand { width: calc(100% - 1.4rem); }
}
</style>
