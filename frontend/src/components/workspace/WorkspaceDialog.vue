<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'

defineProps<{ title: string; icon?: string; wide?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const el = ref<HTMLDialogElement>()
onMounted(() => el.value?.showModal())
onBeforeUnmount(() => el.value?.close())
</script>

<template>
  <dialog
    ref="el"
    :class="['pw-dialog', { wide }]"
    :aria-label="title"
    @cancel.prevent="emit('close')"
    @click.self="emit('close')"
  >
    <div class="dialog-sheet">
      <header class="pw-between">
        <h2 class="pw-inline">
          <span v-if="icon" class="material-symbols-outlined" aria-hidden="true">{{ icon }}</span
          >{{ title }}
        </h2>
        <button class="pw-icon" aria-label="关闭" @click="emit('close')">
          <span class="material-symbols-outlined">close</span>
        </button>
      </header>
      <div class="dialog-content"><slot /></div>
      <footer v-if="$slots.footer"><slot name="footer" /></footer>
    </div>
  </dialog>
</template>
