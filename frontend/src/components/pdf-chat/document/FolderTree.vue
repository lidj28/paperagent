<script setup lang="ts">
/**
 * FolderTree - 文档库文件夹树（分级）
 *
 * 顶部三个伪节点（全部 / 未分类 / 已归档）+ 可嵌套文件夹树。
 * "文件夹"标题栏紧贴第一个文件夹，兼作折叠开关与新建入口。
 * 支持：新建/重命名/改色/删除、拖文档进文件夹归类、拖文件夹实现嵌套、拖到空白处回根级。
 * 删除文件夹只删文件夹本身，子项上移到父级（后端保证，见 document_library.delete_folder）。
 */
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

import { useDocumentLibraryStore } from '@/stores/documentLibrary'
import FolderNode from './FolderNode.vue'
import {
  cancelCreateFolder,
  closeFolderMenu,
  folderUi,
  resetDrag,
  startCreateFolder,
  startRenameFolder,
  toggleFolderSection,
} from './folderTreeUi'

const store = useDocumentLibraryStore()

const COLORS = ['', '#00f2ff', '#7c5cff', '#42d392', '#ffb347', '#ff6b6b', '#f472b6']

const rootCreateInput = ref<HTMLInputElement | null>(null)
const deleteTarget = ref<{ id: string; name: string } | null>(null)

const creatingAtRoot = computed(() => folderUi.creating && folderUi.createParentId === null)
const menuFolder = computed(() =>
  folderUi.menu.folderId ? store.folderMap.get(folderUi.menu.folderId) : undefined
)

watch(creatingAtRoot, async value => {
  if (!value) return
  await nextTick()
  rootCreateInput.value?.focus()
})

defineExpose({ createRootFolder: () => startCreateFolder(null) })

// ── 新建 ────────────────────────────────────────────────────────────────────

async function submitRootCreate() {
  const name = folderUi.createValue.trim()
  cancelCreateFolder()
  if (!name) return
  await store.createFolder(name, null)
}

// ── 右键菜单 ────────────────────────────────────────────────────────────────

function onMenuCreateChild() {
  const id = folderUi.menu.folderId
  closeFolderMenu()
  store.expandFolder(id)
  startCreateFolder(id)
}

function onMenuRename() {
  const folder = menuFolder.value
  closeFolderMenu()
  if (folder) startRenameFolder(folder.id, folder.name)
}

/** 嵌套文件夹回根级：拖到空白处不一定有空白可拖，菜单里给条稳的路 */
async function onMenuMoveToRoot() {
  const id = folderUi.menu.folderId
  closeFolderMenu()
  if (id) await store.moveFolder(id, null)
}

async function onMenuColor(color: string) {
  const id = folderUi.menu.folderId
  closeFolderMenu()
  await store.setFolderColor(id, color)
}

function onMenuDelete() {
  const folder = menuFolder.value
  closeFolderMenu()
  if (folder) deleteTarget.value = { id: folder.id, name: folder.name }
}

async function confirmDelete() {
  const target = deleteTarget.value
  deleteTarget.value = null
  if (!target) return
  await store.removeFolder(target.id)
}

function handleClickOutside(event: MouseEvent) {
  const target = event.target as HTMLElement
  // 行内"更多"按钮自己负责开关菜单，别在同一次点击里被这里关掉
  if (target.closest('.folder-menu') || target.closest('.row-menu-btn')) return
  closeFolderMenu()
}

onMounted(() => document.addEventListener('click', handleClickOutside))
onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
  closeFolderMenu()
})

// ── 拖放：未分类 / 根级 ──────────────────────────────────────────────────────

function allowDropOn(zone: 'uncategorized' | 'root'): boolean {
  const payload = folderUi.dragging
  if (!payload) return false
  if (zone === 'uncategorized') return payload.type === 'document'
  // 根级：只接收文件夹，且它当前不在根级
  if (payload.type !== 'folder') return false
  return !!store.folderMap.get(payload.id)?.parent_id
}

function onZoneDragOver(event: DragEvent, zone: 'uncategorized' | 'root') {
  if (!allowDropOn(zone)) return
  event.preventDefault()
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  folderUi.dragOverId = zone
}

function onZoneDragLeave(zone: 'uncategorized' | 'root') {
  if (folderUi.dragOverId === zone) folderUi.dragOverId = null
}

async function onZoneDrop(event: DragEvent, zone: 'uncategorized' | 'root') {
  event.preventDefault()
  const payload = folderUi.dragging
  const allowed = allowDropOn(zone)
  resetDrag()
  if (!payload || !allowed) return

  if (zone === 'uncategorized') await store.setDocumentFolder(payload.id, null)
  else await store.moveFolder(payload.id, null)
}
</script>

<template>
  <div class="folder-tree">
    <!-- 伪节点：全部 / 未分类 / 已归档 -->
    <div
      class="folder-row scope-row"
      :class="{ selected: store.scope === 'all' }"
      @click="store.selectScope('all')"
    >
      <span class="material-symbols-outlined scope-icon">inbox</span>
      <span class="scope-name">全部文档</span>
      <span class="scope-count">{{ store.totalCount }}</span>
    </div>

    <div
      class="folder-row scope-row"
      :class="{
        selected: store.scope === 'uncategorized',
        'drop-active': folderUi.dragOverId === 'uncategorized',
      }"
      @click="store.selectScope('uncategorized')"
      @dragover="onZoneDragOver($event, 'uncategorized')"
      @dragleave="onZoneDragLeave('uncategorized')"
      @drop="onZoneDrop($event, 'uncategorized')"
    >
      <span class="material-symbols-outlined scope-icon">folder_off</span>
      <span class="scope-name">未分类</span>
      <span class="scope-count">{{ store.uncategorizedCount }}</span>
    </div>

    <div
      class="folder-row scope-row"
      :class="{ selected: store.scope === 'archived' }"
      @click="store.selectScope('archived')"
    >
      <span class="material-symbols-outlined scope-icon">archive</span>
      <span class="scope-name">已归档</span>
      <span class="scope-count">{{ store.archivedCount }}</span>
    </div>

    <!-- "文件夹"标题栏：折叠开关 + 新建根文件夹，紧贴下面第一个文件夹 -->
    <div class="tree-header">
      <button class="tree-toggle" @click="toggleFolderSection">
        <span class="material-symbols-outlined">
          {{ folderUi.foldersOpen ? 'expand_more' : 'chevron_right' }}
        </span>
        文件夹
      </button>
      <button class="tree-add" title="新建文件夹" @click.stop="startCreateFolder(null)">
        <span class="material-symbols-outlined">create_new_folder</span>
      </button>
    </div>

    <!-- 文件夹树 -->
    <div
      v-show="folderUi.foldersOpen"
      class="tree-body"
      :class="{ 'drop-active': folderUi.dragOverId === 'root' }"
      @dragover="onZoneDragOver($event, 'root')"
      @dragleave="onZoneDragLeave('root')"
      @drop="onZoneDrop($event, 'root')"
    >
      <FolderNode v-for="node in store.folderTree" :key="node.id" :node="node" />

      <!-- 根级内联新建 -->
      <div v-if="creatingAtRoot" class="folder-row creating">
        <span class="material-symbols-outlined folder-icon">create_new_folder</span>
        <input
          ref="rootCreateInput"
          v-model="folderUi.createValue"
          class="inline-input"
          placeholder="文件夹名称"
          @blur="submitRootCreate"
          @keydown.enter.prevent="submitRootCreate"
          @keydown.esc.prevent="cancelCreateFolder"
        />
      </div>

      <div v-if="!store.folderTree.length && !creatingAtRoot" class="tree-empty">
        还没有文件夹，点右上角
        <span class="material-symbols-outlined">create_new_folder</span> 新建
      </div>
    </div>

    <!-- 右键菜单 -->
    <Teleport to="body">
      <div
        v-if="folderUi.menu.visible"
        class="folder-menu"
        :style="{ left: folderUi.menu.x + 'px', top: folderUi.menu.y + 'px' }"
      >
        <button class="menu-item" @click="onMenuCreateChild">
          <span class="material-symbols-outlined">create_new_folder</span>
          新建子文件夹
        </button>
        <button class="menu-item" @click="onMenuRename">
          <span class="material-symbols-outlined">edit</span>
          重命名
        </button>
        <button v-if="menuFolder?.parent_id" class="menu-item" @click="onMenuMoveToRoot">
          <span class="material-symbols-outlined">drive_file_move</span>
          移到根级
        </button>
        <div class="menu-colors">
          <button
            v-for="color in COLORS"
            :key="color || 'default'"
            class="color-dot"
            :class="{ none: !color, active: (menuFolder?.color || '') === color }"
            :style="color ? { background: color } : undefined"
            :title="color ? color : '默认颜色'"
            @click="onMenuColor(color)"
          ></button>
        </div>
        <div class="menu-divider"></div>
        <button class="menu-item danger" @click="onMenuDelete">
          <span class="material-symbols-outlined">delete</span>
          删除文件夹
        </button>
      </div>
    </Teleport>

    <!-- 删除确认 -->
    <Teleport to="body">
      <div v-if="deleteTarget" class="dialog-overlay" @click.self="deleteTarget = null">
        <div class="confirm-dialog">
          <div class="dialog-icon">
            <span class="material-symbols-outlined">folder_delete</span>
          </div>
          <h3 class="dialog-title">删除文件夹</h3>
          <p class="dialog-message">
            确定删除 <strong>"{{ deleteTarget.name }}"</strong> 吗？<br />
            其中的文档<strong>不会被删除</strong>，会连同子文件夹一起上移到上一级。
          </p>
          <div class="dialog-actions">
            <button class="btn-cancel" @click="deleteTarget = null">取消</button>
            <button class="btn-delete" @click="confirmDelete">删除</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.folder-tree {
  display: flex;
  flex-direction: column;
  padding: 4px;
}

/* 伪节点 */
.folder-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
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

.scope-icon,
.folder-icon {
  font-size: 16px;
  color: var(--c-text-muted, #6b7280);
  flex-shrink: 0;
}

.folder-row.selected .scope-icon {
  color: inherit;
}

.scope-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.scope-count {
  font-size: 0.68rem;
  color: var(--c-text-muted, #6b7280);
}

/* "文件夹"标题栏 */
.tree-header {
  display: flex;
  align-items: center;
  margin-top: 6px;
  padding: 2px 4px 2px 2px;
}

.tree-toggle {
  display: flex;
  align-items: center;
  gap: 2px;
  flex: 1;
  min-width: 0;
  background: transparent;
  border: none;
  padding: 2px 0;
  color: var(--c-text-muted, #6b7280);
  font-size: 0.7rem;
  font-weight: 600;
  letter-spacing: 0.5px;
  cursor: pointer;
}

.tree-toggle:hover {
  color: var(--c-text-main, #e6e6e6);
}

.tree-toggle .material-symbols-outlined {
  font-size: 16px;
}

.tree-add {
  width: 20px;
  height: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  border-radius: 4px;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
  flex-shrink: 0;
}

.tree-add:hover {
  background: rgba(255, 255, 255, 0.08);
  color: var(--c-primary, #00f2ff);
}

.tree-add .material-symbols-outlined {
  font-size: 16px;
}

.tree-body {
  min-height: 28px;
  /* 底部留一条空白，保证"拖回根级"永远有落点 */
  padding-bottom: 12px;
  border-radius: 6px;
}

.tree-body.drop-active {
  box-shadow: inset 0 0 0 1px var(--c-primary, #00f2ff);
}

.tree-empty {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 8px;
  font-size: 0.72rem;
  color: var(--c-text-muted, #6b7280);
}

.tree-empty .material-symbols-outlined {
  font-size: 14px;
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

/* 右键菜单 */
.folder-menu {
  position: fixed;
  min-width: 170px;
  background: var(--bg-panel, #111822);
  border: 1px solid var(--border-color, rgba(255, 255, 255, 0.1));
  border-radius: 8px;
  padding: 4px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4);
  z-index: 10000;
}

.menu-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 12px;
  background: transparent;
  border: none;
  color: var(--c-text-main, #e6e6e6);
  font-size: 0.82rem;
  text-align: left;
  cursor: pointer;
  border-radius: 4px;
}

.menu-item:hover {
  background: rgba(255, 255, 255, 0.08);
}

.menu-item .material-symbols-outlined {
  font-size: 17px;
  color: var(--c-text-muted, #6b7280);
}

.menu-item.danger:hover,
.menu-item.danger:hover .material-symbols-outlined {
  color: var(--c-alert, #ff3e3e);
}

.menu-item.danger:hover {
  background: rgba(255, 62, 62, 0.15);
}

.menu-colors {
  display: flex;
  gap: 6px;
  padding: 6px 12px;
}

.color-dot {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 1px solid var(--border-color, rgba(255, 255, 255, 0.2));
  cursor: pointer;
  padding: 0;
}

.color-dot.none {
  background: transparent;
  position: relative;
}

.color-dot.none::after {
  content: '';
  position: absolute;
  inset: 5px 1px;
  border-top: 1px solid var(--c-text-muted, #6b7280);
  transform: rotate(-45deg);
}

.color-dot.active {
  box-shadow: 0 0 0 2px var(--c-primary, #00f2ff);
}

.menu-divider {
  height: 1px;
  background: var(--border-color, rgba(255, 255, 255, 0.08));
  margin: 4px 8px;
}

/* 删除确认 */
.dialog-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 10001;
}

.confirm-dialog {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  padding: 24px;
  width: 340px;
  text-align: center;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2), 0 2px 10px rgba(0, 0, 0, 0.1);
}

.dialog-icon {
  width: 48px;
  height: 48px;
  margin: 0 auto 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 62, 62, 0.12);
  border-radius: 50%;
}

.dialog-icon .material-symbols-outlined {
  font-size: 24px;
  color: var(--c-alert, #ff3e3e);
}

.dialog-title {
  margin: 0 0 8px;
  font-size: 1rem;
  font-weight: 600;
  color: var(--c-text-main, #e6e6e6);
}

.dialog-message {
  margin: 0 0 20px;
  font-size: 0.82rem;
  color: var(--c-text-muted, #6b7280);
  line-height: 1.6;
}

.dialog-message strong {
  color: var(--c-text-main, #e6e6e6);
}

.dialog-actions {
  display: flex;
  gap: 8px;
  justify-content: center;
}

.btn-cancel,
.btn-delete {
  padding: 8px 20px;
  border-radius: 6px;
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  border: none;
  transition: all 0.15s ease;
}

.btn-cancel {
  background: var(--bg-panel-hover);
  color: var(--c-text-main, #e6e6e6);
}

.btn-cancel:hover {
  opacity: 0.8;
}

.btn-delete {
  background: var(--c-alert, #ff3e3e);
  color: #fff;
}

.btn-delete:hover {
  background: #e63535;
}
</style>

<style>
[data-theme='light'] .dialog-overlay {
  background: transparent !important;
}
</style>
