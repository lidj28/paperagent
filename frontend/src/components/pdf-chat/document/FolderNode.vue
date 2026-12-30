<script setup lang="ts">
/**
 * FolderNode - 文件夹树的递归节点
 *
 * 一个节点负责：折叠箭头 / 选中 / 计数 / 行内操作（新建子文件夹、更多菜单）/
 * 右键菜单 / 内联重命名 / 内联新建子文件夹 / 拖入（文档归类、文件夹嵌套）。
 * 跨层级共享的 UI 状态见 folderTreeUi.ts。
 */
import { computed, nextTick, ref, watch } from 'vue'

import { useDocumentLibraryStore } from '@/stores/documentLibrary'
import type { FolderNodeData } from '@/stores/documentLibrary'
import {
  cancelCreateFolder,
  cancelRenameFolder,
  closeFolderMenu,
  folderUi,
  resetDrag,
  startCreateFolder,
} from './folderTreeUi'

const props = defineProps<{ node: FolderNodeData }>()

const store = useDocumentLibraryStore()

const renameInput = ref<HTMLInputElement | null>(null)
const createInput = ref<HTMLInputElement | null>(null)

const expanded = computed(() => store.isExpanded(props.node.id))
const selected = computed(
  () => store.scope === 'folder' && store.selectedFolderId === props.node.id
)
const renaming = computed(() => folderUi.renamingId === props.node.id)
const creatingChild = computed(
  () => folderUi.creating && folderUi.createParentId === props.node.id
)
const dropActive = computed(() => folderUi.dragOverId === props.node.id)
/** 菜单开着时按钮常驻显示，不然鼠标一移开菜单就"没了来源" */
const menuOpen = computed(() => folderUi.menu.visible && folderUi.menu.folderId === props.node.id)

watch(renaming, async value => {
  if (!value) return
  await nextTick()
  renameInput.value?.focus()
  renameInput.value?.select()
})

watch(creatingChild, async value => {
  if (!value) return
  await nextTick()
  createInput.value?.focus()
})

// ── 交互 ────────────────────────────────────────────────────────────────────

function onSelect() {
  store.selectFolder(props.node.id)
  if (props.node.children.length && !expanded.value) store.expandFolder(props.node.id)
}

function onToggle(event: MouseEvent) {
  event.stopPropagation()
  store.toggleExpanded(props.node.id)
}

function onContextMenu(event: MouseEvent) {
  event.preventDefault()
  event.stopPropagation()
  folderUi.menu = { visible: true, x: event.clientX, y: event.clientY, folderId: props.node.id }
}

/** 行内"+"：不用右键也能建子文件夹 */
function onAddChild(event: MouseEvent) {
  event.stopPropagation()
  closeFolderMenu()
  store.expandFolder(props.node.id)
  startCreateFolder(props.node.id)
}

/** 行内"更多"：开同一个菜单，落点贴着按钮 */
function onMoreMenu(event: MouseEvent) {
  event.stopPropagation()
  if (menuOpen.value) {
    closeFolderMenu()
    return
  }
  const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
  folderUi.menu = {
    visible: true,
    // 菜单右边缘对齐按钮右边缘（宽约 176），左侧留 8px 不贴边
    x: Math.max(8, rect.right - 176),
    y: rect.bottom + 4,
    folderId: props.node.id,
  }
}

async function submitRename() {
  const name = folderUi.renameValue.trim()
  const id = props.node.id
  cancelRenameFolder()
  if (!name || name === props.node.name) return
  await store.renameFolder(id, name)
}

async function submitCreate() {
  const name = folderUi.createValue.trim()
  const parentId = props.node.id
  cancelCreateFolder()
  if (!name) return
  await store.createFolder(name, parentId)
}

// ── 拖拽 ────────────────────────────────────────────────────────────────────

function onDragStart(event: DragEvent) {
  folderUi.dragging = { type: 'folder', id: props.node.id }
  event.dataTransfer?.setData('text/plain', props.node.id)
  if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
}

function onDragEnd() {
  resetDrag()
}

/** 文档随便放；文件夹不能放进自己或自己的后代 */
function canDrop(): boolean {
  const payload = folderUi.dragging
  if (!payload) return false
  if (payload.type === 'document') return true
  if (payload.id === props.node.id) return false
  return !store.descendantIds(payload.id).has(props.node.id)
}

function onDragOver(event: DragEvent) {
  if (!canDrop()) return
  event.preventDefault()
  event.stopPropagation()
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  folderUi.dragOverId = props.node.id
}

function onDragLeave() {
  if (folderUi.dragOverId === props.node.id) folderUi.dragOverId = null
}

async function onDrop(event: DragEvent) {
  event.preventDefault()
  event.stopPropagation()
  const payload = folderUi.dragging
  const allowed = canDrop()
  resetDrag()
  if (!payload || !allowed) return

  if (payload.type === 'document') {
    await store.setDocumentFolder(payload.id, props.node.id)
  } else {
    await store.moveFolder(payload.id, props.node.id)
  }
  store.expandFolder(props.node.id)
}
</script>

<template>
  <div class="folder-node">
    <div
      class="folder-row"
      :class="{ selected, 'drop-active': dropActive }"
      :style="{ paddingLeft: 6 + node.depth * 14 + 'px' }"
      draggable="true"
      :title="node.name"
      @click="onSelect"
      @contextmenu="onContextMenu"
      @dragstart="onDragStart"
      @dragend="onDragEnd"
      @dragover="onDragOver"
      @dragleave="onDragLeave"
      @drop="onDrop"
    >
      <button
        class="twisty"
        :class="{ invisible: !node.children.length }"
        tabindex="-1"
        @click="onToggle"
      >
        <span class="material-symbols-outlined">
          {{ expanded ? 'expand_more' : 'chevron_right' }}
        </span>
      </button>

      <span
        class="material-symbols-outlined folder-icon"
        :style="node.color ? { color: node.color } : undefined"
      >
        {{ expanded && node.children.length ? 'folder_open' : 'folder' }}
      </span>

      <input
        v-if="renaming"
        ref="renameInput"
        v-model="folderUi.renameValue"
        class="inline-input"
        @click.stop
        @blur="submitRename"
        @keydown.enter.prevent="submitRename"
        @keydown.esc.prevent="cancelRenameFolder"
      />
      <span v-else class="folder-name">{{ node.name }}</span>

      <span v-if="!renaming && node.totalCount > 0" class="folder-count">{{ node.totalCount }}</span>

      <!-- 行内操作：悬停（或菜单打开时）显示 -->
      <span v-if="!renaming" class="row-actions" :class="{ pinned: menuOpen }">
        <button class="row-btn" title="新建子文件夹" tabindex="-1" @click="onAddChild">
          <span class="material-symbols-outlined">create_new_folder</span>
        </button>
        <button
          class="row-btn row-menu-btn"
          title="更多操作"
          tabindex="-1"
          @click="onMoreMenu"
        >
          <span class="material-symbols-outlined">more_horiz</span>
        </button>
      </span>
    </div>

    <!-- 内联新建子文件夹 -->
    <div
      v-if="creatingChild"
      class="folder-row creating"
      :style="{ paddingLeft: 6 + (node.depth + 1) * 14 + 'px' }"
    >
      <span class="twisty invisible"></span>
      <span class="material-symbols-outlined folder-icon">create_new_folder</span>
      <input
        ref="createInput"
        v-model="folderUi.createValue"
        class="inline-input"
        placeholder="文件夹名称"
        @click.stop
        @blur="submitCreate"
        @keydown.enter.prevent="submitCreate"
        @keydown.esc.prevent="cancelCreateFolder"
      />
    </div>

    <!-- 子节点 -->
    <template v-if="expanded">
      <FolderNode v-for="child in node.children" :key="child.id" :node="child" />
    </template>
  </div>
</template>

<style scoped>
.folder-row {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px 4px 6px;
  border-radius: 6px;
  cursor: pointer;
  font-size: 0.8rem;
  color: var(--c-text-main, #e6e6e6);
  transition: background 0.12s ease, box-shadow 0.12s ease;
  user-select: none;
}

.folder-row:hover {
  background: rgba(255, 255, 255, 0.05);
}

.folder-row.selected {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
  color: var(--c-primary, #00f2ff);
}

.folder-row.drop-active {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.16));
  box-shadow: inset 0 0 0 1px var(--c-primary, #00f2ff);
}

.folder-row.creating {
  cursor: default;
}

.twisty {
  width: 16px;
  height: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  padding: 0;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
  flex-shrink: 0;
}

.twisty.invisible {
  visibility: hidden;
}

.twisty .material-symbols-outlined {
  font-size: 16px;
}

.folder-icon {
  font-size: 16px;
  color: var(--c-text-muted, #6b7280);
  flex-shrink: 0;
}

.folder-row.selected .folder-icon {
  color: inherit;
}

.folder-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.folder-count {
  font-size: 0.68rem;
  color: var(--c-text-muted, #6b7280);
  flex-shrink: 0;
}

/* 行内操作：默认隐藏，悬停/菜单打开时顶替计数 */
.row-actions {
  display: none;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
  margin-right: -4px;
}

.folder-row:hover .row-actions,
.row-actions.pinned {
  display: flex;
}

.folder-row:hover .folder-count,
.folder-row:has(.row-actions.pinned) .folder-count {
  display: none;
}

.row-btn {
  width: 18px;
  height: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  border-radius: 4px;
  padding: 0;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
}

.row-btn:hover {
  background: rgba(255, 255, 255, 0.12);
  color: var(--c-primary, #00f2ff);
}

.row-btn .material-symbols-outlined {
  font-size: 15px;
}

.inline-input {
  flex: 1;
  min-width: 0;
  padding: 2px 6px;
  background: var(--bg-main, #0a0e14);
  border: 1px solid var(--c-primary, #00f2ff);
  border-radius: 4px;
  color: var(--c-text-main, #e6e6e6);
  font-size: 0.78rem;
  outline: none;
}
</style>
