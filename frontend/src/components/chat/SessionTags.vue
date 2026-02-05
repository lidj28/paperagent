<script setup lang="ts">
/**
 * Session Tags Component
 * Manage tags for a chat session
 */
import { ref, computed } from 'vue'
import { useMessagesStore } from '@/stores/messages'

const props = defineProps<{
  sessionId: string
  tags: string[]
}>()

const emit = defineEmits<{
  'update:tags': [tags: string[]]
}>()

const store = useMessagesStore()

const isEditing = ref(false)
const newTag = ref('')
const inputRef = ref<HTMLInputElement | null>(null)

// All available tags for suggestions
const allTags = computed(() => store.getAllTags())

// Suggested tags (not already on this session)
const suggestions = computed(() => {
  if (!newTag.value) return allTags.value.filter(t => !props.tags.includes(t)).slice(0, 5)
  const query = newTag.value.toLowerCase()
  return allTags.value
    .filter(t => !props.tags.includes(t) && t.toLowerCase().includes(query))
    .slice(0, 5)
})

function startEditing() {
  isEditing.value = true
  setTimeout(() => inputRef.value?.focus(), 0)
}

function stopEditing() {
  isEditing.value = false
  newTag.value = ''
}

function addTag(tag: string) {
  const trimmed = tag.trim()
  if (!trimmed || props.tags.includes(trimmed)) return

  store.addSessionTags(props.sessionId, [trimmed])
  emit('update:tags', [...props.tags, trimmed])
  newTag.value = ''
}

function removeTag(tag: string) {
  store.removeSessionTags(props.sessionId, [tag])
  emit('update:tags', props.tags.filter(t => t !== tag))
}

function handleKeyDown(e: KeyboardEvent) {
  if (e.key === 'Enter' && newTag.value.trim()) {
    e.preventDefault()
    addTag(newTag.value)
  } else if (e.key === 'Escape') {
    stopEditing()
  } else if (e.key === 'Backspace' && !newTag.value && props.tags.length > 0) {
    removeTag(props.tags[props.tags.length - 1])
  }
}
</script>

<template>
  <div class="session-tags" :class="{ editing: isEditing }">
    <!-- Existing tags -->
    <div class="tags-list">
      <span
        v-for="tag in tags"
        :key="tag"
        class="tag"
      >
        {{ tag }}
        <button
          v-if="isEditing"
          class="remove-btn"
          @click.stop="removeTag(tag)"
        >
          <span class="material-symbols-outlined">close</span>
        </button>
      </span>

      <!-- Add tag button / input -->
      <template v-if="isEditing">
        <input
          ref="inputRef"
          v-model="newTag"
          type="text"
          class="tag-input"
          placeholder="添加标签..."
          @keydown="handleKeyDown"
          @blur="stopEditing"
        />
      </template>
      <button
        v-else
        class="add-tag-btn"
        @click="startEditing"
      >
        <span class="material-symbols-outlined">add</span>
        添加标签
      </button>
    </div>

    <!-- Suggestions dropdown -->
    <div v-if="isEditing && suggestions.length > 0" class="suggestions">
      <button
        v-for="suggestion in suggestions"
        :key="suggestion"
        class="suggestion-item"
        @mousedown.prevent="addTag(suggestion)"
      >
        <span class="material-symbols-outlined">label</span>
        {{ suggestion }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.session-tags {
  position: relative;
}

.tags-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  font-size: 0.75rem;
  border-radius: 12px;
  transition: all 0.15s ease;
}

.remove-btn {
  width: 14px;
  height: 14px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-primary);
  cursor: pointer;
  padding: 0;
  opacity: 0.7;
  transition: opacity 0.15s ease;
}

.remove-btn:hover {
  opacity: 1;
}

.remove-btn .material-symbols-outlined {
  font-size: 12px;
}

.add-tag-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  background: transparent;
  border: 1px dashed var(--c-border);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  border-radius: 12px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.add-tag-btn:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.add-tag-btn .material-symbols-outlined {
  font-size: 14px;
}

.tag-input {
  min-width: 80px;
  max-width: 150px;
  padding: 4px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-primary);
  border-radius: 12px;
  color: var(--c-text-main);
  font-size: 0.75rem;
  outline: none;
}

.tag-input::placeholder {
  color: var(--c-text-muted);
}

.suggestions {
  position: absolute;
  top: 100%;
  left: 0;
  margin-top: 4px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2);
  overflow: hidden;
  z-index: 10;
  min-width: 150px;
}

.suggestion-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 12px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.8rem;
  cursor: pointer;
  text-align: left;
  transition: background 0.15s ease;
}

.suggestion-item:hover {
  background: var(--c-primary-dim);
}

.suggestion-item .material-symbols-outlined {
  font-size: 16px;
  color: var(--c-text-muted);
}
</style>
