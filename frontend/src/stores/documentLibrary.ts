/**
 * Document Library Store - 文档库分级分类
 *
 * 分级：可嵌套文件夹树（一个文档最多一个 folder_id）
 * 分类：标签（一个文档多个 tag）
 * 另有 置顶 / 归档 两个开关。
 *
 * 数据全部来自后端 SQLite；文档的归属信息（folder_id/tags/pinned/archived）
 * 随 `GET /api/pdf-chat/sessions` 一起返回，这里用 docMeta 做一份可乐观更新的镜像。
 * 只有"展开了哪些文件夹"这种纯 UI 状态留在 localStorage。
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import * as libraryApi from '@/api/documentLibrary'
import type { DocumentMeta, FolderInfo, TagInfo } from '@/api/documentLibrary'
import type { SessionInfo } from '@/api/pdfChat'

export type LibraryScope = 'all' | 'uncategorized' | 'archived' | 'folder'

export interface FolderNodeData extends FolderInfo {
  children: FolderNodeData[]
  /** 含子树的文档数 */
  totalCount: number
  depth: number
}

const EXPANDED_KEY = 'pdfchat_folder_expanded'
const LEGACY_META_KEY = 'pdfchat_session_meta'
const MIGRATED_KEY = 'pdfchat_session_meta_migrated'

function loadExpanded(): Set<string> {
  try {
    const raw = localStorage.getItem(EXPANDED_KEY)
    if (!raw) return new Set()
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? new Set(parsed.map(String)) : new Set()
  } catch {
    return new Set()
  }
}

function emptyMeta(id: string): DocumentMeta {
  return { id, folder_id: null, tags: [], pinned: false, archived: false }
}

export const useDocumentLibraryStore = defineStore('documentLibrary', () => {
  // ==================== State ====================

  const folders = ref<FolderInfo[]>([])
  const tags = ref<TagInfo[]>([])
  const uncategorizedCount = ref(0)
  const archivedCount = ref(0)
  const totalCount = ref(0)

  /** sessionId -> 归属信息（乐观更新的镜像） */
  const docMeta = ref<Map<string, DocumentMeta>>(new Map())

  const loading = ref(false)
  const loaded = ref(false)
  const expandedIds = ref<Set<string>>(loadExpanded())

  // 筛选状态
  const scope = ref<LibraryScope>('all')
  const selectedFolderId = ref<string | null>(null)
  const selectedTags = ref<string[]>([])
  /** 选中文件夹时是否连带显示子文件夹里的文档 */
  const includeSubfolders = ref(true)

  // ==================== Getters ====================

  /** 直属文档数按 docMeta 实时统计（乐观更新后立刻反映，不必等 tree 刷新）；与列表一致，不含归档 */
  const directCounts = computed(() => {
    const counts = new Map<string, number>()
    for (const meta of docMeta.value.values()) {
      if (!meta.folder_id || meta.archived) continue
      counts.set(meta.folder_id, (counts.get(meta.folder_id) || 0) + 1)
    }
    return counts
  })

  const folderTree = computed<FolderNodeData[]>(() => {
    const childrenOf = new Map<string | null, FolderInfo[]>()
    for (const folder of folders.value) {
      const key = folder.parent_id || null
      const list = childrenOf.get(key)
      if (list) list.push(folder)
      else childrenOf.set(key, [folder])
    }

    const build = (parentId: string | null, depth: number): FolderNodeData[] => {
      const list = childrenOf.get(parentId) || []
      return list.map(folder => {
        const children = build(folder.id, depth + 1)
        const direct = directCounts.value.get(folder.id) ?? folder.doc_count ?? 0
        return {
          ...folder,
          children,
          depth,
          totalCount: children.reduce((sum, c) => sum + c.totalCount, direct),
        }
      })
    }
    return build(null, 0)
  })

  const folderMap = computed(() => {
    const map = new Map<string, FolderInfo>()
    for (const folder of folders.value) map.set(folder.id, folder)
    return map
  })

  const allTagNames = computed(() => tags.value.map(t => t.name))

  function folderName(folderId?: string | null): string {
    if (!folderId) return ''
    return folderMap.value.get(folderId)?.name || ''
  }

  /** 文件夹的全部后代 id（含自身之外的所有层级） */
  function descendantIds(folderId: string): Set<string> {
    const childrenOf = new Map<string | null, string[]>()
    for (const folder of folders.value) {
      const key = folder.parent_id || null
      const list = childrenOf.get(key)
      if (list) list.push(folder.id)
      else childrenOf.set(key, [folder.id])
    }
    const result = new Set<string>()
    const stack = [...(childrenOf.get(folderId) || [])]
    while (stack.length) {
      const current = stack.pop()!
      if (result.has(current)) continue
      result.add(current)
      stack.push(...(childrenOf.get(current) || []))
    }
    return result
  }

  function getMeta(sessionId: string): DocumentMeta {
    return docMeta.value.get(sessionId) || emptyMeta(sessionId)
  }

  function isPinned(sessionId: string): boolean {
    return getMeta(sessionId).pinned
  }

  function isArchived(sessionId: string): boolean {
    return getMeta(sessionId).archived
  }

  function getTags(sessionId: string): string[] {
    return getMeta(sessionId).tags
  }

  /** 按当前筛选条件过滤文档列表 */
  function filterDocuments(sessions: SessionInfo[]): SessionInfo[] {
    let result = sessions

    if (scope.value === 'archived') {
      result = result.filter(s => getMeta(s.id).archived)
    } else {
      result = result.filter(s => !getMeta(s.id).archived)
      if (scope.value === 'uncategorized') {
        result = result.filter(s => !getMeta(s.id).folder_id)
      } else if (scope.value === 'folder' && selectedFolderId.value) {
        const allowed = new Set<string>([selectedFolderId.value])
        if (includeSubfolders.value) {
          for (const id of descendantIds(selectedFolderId.value)) allowed.add(id)
        }
        result = result.filter(s => {
          const fid = getMeta(s.id).folder_id
          return !!fid && allowed.has(fid)
        })
      }
    }

    if (selectedTags.value.length) {
      result = result.filter(s => {
        const docTags = getMeta(s.id).tags
        return selectedTags.value.every(t => docTags.includes(t))
      })
    }

    return result
  }

  // ==================== 加载 ====================

  async function refreshTree(): Promise<void> {
    const data = await libraryApi.getTree()
    folders.value = data.folders
    tags.value = data.tags
    uncategorizedCount.value = data.uncategorized_count
    archivedCount.value = data.archived_count
    totalCount.value = data.total_count
  }

  async function ensureLoaded(force = false): Promise<void> {
    if (loaded.value && !force) return
    if (loading.value) return
    loading.value = true
    try {
      await refreshTree()
      loaded.value = true
    } catch (e) {
      console.error('[documentLibrary] 加载文件夹树失败:', e)
    } finally {
      loading.value = false
    }
  }

  /** 用 sessions 列表里的归属字段刷新本地镜像 */
  function syncSessions(sessions: SessionInfo[]): void {
    const map = new Map(docMeta.value)
    for (const s of sessions) {
      map.set(s.id, {
        id: s.id,
        folder_id: s.folder_id ?? null,
        tags: s.tags ? [...s.tags] : [],
        pinned: !!s.pinned,
        archived: !!s.archived,
      })
    }
    docMeta.value = map
  }

  function forgetDocument(sessionId: string): void {
    const map = new Map(docMeta.value)
    map.delete(sessionId)
    docMeta.value = map
  }

  // ==================== 展开状态 ====================

  function persistExpanded(): void {
    try {
      localStorage.setItem(EXPANDED_KEY, JSON.stringify([...expandedIds.value]))
    } catch (e) {
      console.error('[documentLibrary] 保存展开状态失败:', e)
    }
  }

  function isExpanded(folderId: string): boolean {
    return expandedIds.value.has(folderId)
  }

  function toggleExpanded(folderId: string): void {
    const next = new Set(expandedIds.value)
    if (next.has(folderId)) next.delete(folderId)
    else next.add(folderId)
    expandedIds.value = next
    persistExpanded()
  }

  function expandFolder(folderId: string): void {
    if (expandedIds.value.has(folderId)) return
    const next = new Set(expandedIds.value)
    next.add(folderId)
    expandedIds.value = next
    persistExpanded()
  }

  // ==================== 筛选 ====================

  function selectScope(next: Exclude<LibraryScope, 'folder'>): void {
    scope.value = next
    selectedFolderId.value = null
  }

  function selectFolder(folderId: string): void {
    scope.value = 'folder'
    selectedFolderId.value = folderId
  }

  function toggleTag(tag: string): void {
    const index = selectedTags.value.indexOf(tag)
    if (index >= 0) selectedTags.value.splice(index, 1)
    else selectedTags.value.push(tag)
  }

  function clearTagFilter(): void {
    selectedTags.value = []
  }

  // ==================== 文件夹 CRUD ====================

  async function createFolder(name: string, parentId: string | null = null): Promise<FolderInfo | null> {
    try {
      const { folder } = await libraryApi.createFolder({ name, parent_id: parentId })
      folders.value = [...folders.value, folder]
      if (parentId) expandFolder(parentId)
      return folder
    } catch (e) {
      console.error('[documentLibrary] 新建文件夹失败:', e)
      return null
    }
  }

  function applyFolder(folder: FolderInfo): void {
    folders.value = folders.value.map(f => (f.id === folder.id ? { ...f, ...folder } : f))
  }

  async function renameFolder(folderId: string, name: string): Promise<boolean> {
    try {
      const { folder } = await libraryApi.updateFolder(folderId, { name })
      applyFolder(folder)
      return true
    } catch (e) {
      console.error('[documentLibrary] 重命名文件夹失败:', e)
      return false
    }
  }

  async function setFolderColor(folderId: string, color: string): Promise<boolean> {
    try {
      const { folder } = await libraryApi.updateFolder(folderId, { color })
      applyFolder(folder)
      return true
    } catch (e) {
      console.error('[documentLibrary] 修改文件夹颜色失败:', e)
      return false
    }
  }

  /** 移动文件夹；targetId 为 null 表示移到根级 */
  async function moveFolder(folderId: string, targetId: string | null): Promise<boolean> {
    if (folderId === targetId) return false
    try {
      const { folder } = targetId
        ? await libraryApi.updateFolder(folderId, { parent_id: targetId })
        : await libraryApi.updateFolder(folderId, { move_to_root: true })
      applyFolder(folder)
      if (targetId) expandFolder(targetId)
      return true
    } catch (e) {
      console.error('[documentLibrary] 移动文件夹失败:', e)
      return false
    }
  }

  async function removeFolder(folderId: string): Promise<boolean> {
    try {
      await libraryApi.deleteFolder(folderId)
      // 后端把子文件夹与文档上移到父级，本地同步做同样的事
      const parentId = folderMap.value.get(folderId)?.parent_id || null
      folders.value = folders.value
        .filter(f => f.id !== folderId)
        .map(f => (f.parent_id === folderId ? { ...f, parent_id: parentId } : f))
      const map = new Map(docMeta.value)
      for (const [id, meta] of map) {
        if (meta.folder_id === folderId) map.set(id, { ...meta, folder_id: parentId })
      }
      docMeta.value = map
      if (selectedFolderId.value === folderId) selectScope('all')
      await refreshTree()
      return true
    } catch (e) {
      console.error('[documentLibrary] 删除文件夹失败:', e)
      return false
    }
  }

  // ==================== 文档归属 ====================

  /** 乐观更新：先改本地镜像，失败回滚；成功后异步刷新计数 */
  async function patchDocument(
    sessionId: string,
    optimistic: Partial<DocumentMeta>,
    payload: Parameters<typeof libraryApi.updateDocument>[1]
  ): Promise<boolean> {
    const before = docMeta.value.get(sessionId)
    const map = new Map(docMeta.value)
    map.set(sessionId, { ...emptyMeta(sessionId), ...before, ...optimistic })
    docMeta.value = map

    try {
      const { document } = await libraryApi.updateDocument(sessionId, payload)
      const next = new Map(docMeta.value)
      next.set(sessionId, document)
      docMeta.value = next
      refreshTree().catch(() => {})
      return true
    } catch (e) {
      const rollback = new Map(docMeta.value)
      if (before) rollback.set(sessionId, before)
      else rollback.delete(sessionId)
      docMeta.value = rollback
      console.error('[documentLibrary] 更新文档归属失败:', e)
      return false
    }
  }

  async function setDocumentFolder(sessionId: string, folderId: string | null): Promise<boolean> {
    return patchDocument(
      sessionId,
      { folder_id: folderId },
      folderId ? { folder_id: folderId } : { clear_folder: true }
    )
  }

  async function setDocumentTags(sessionId: string, nextTags: string[]): Promise<boolean> {
    const deduped = [...new Set(nextTags.map(t => t.trim()).filter(Boolean))]
    return patchDocument(sessionId, { tags: deduped }, { tags: deduped })
  }

  async function setPinned(sessionId: string, pinned: boolean): Promise<boolean> {
    return patchDocument(sessionId, { pinned }, { pinned })
  }

  async function togglePin(sessionId: string): Promise<boolean> {
    return setPinned(sessionId, !isPinned(sessionId))
  }

  async function setArchived(sessionId: string, archived: boolean): Promise<boolean> {
    return patchDocument(sessionId, { archived }, { archived })
  }

  async function toggleArchive(sessionId: string): Promise<boolean> {
    return setArchived(sessionId, !isArchived(sessionId))
  }

  // ==================== 标签全局管理 ====================

  async function renameTag(oldName: string, newName: string): Promise<boolean> {
    try {
      await libraryApi.renameTag(oldName, newName)
      const map = new Map(docMeta.value)
      for (const [id, meta] of map) {
        if (!meta.tags.includes(oldName)) continue
        const next = meta.tags.map(t => (t === oldName ? newName : t))
        map.set(id, { ...meta, tags: [...new Set(next)] })
      }
      docMeta.value = map
      const index = selectedTags.value.indexOf(oldName)
      if (index >= 0) selectedTags.value.splice(index, 1, newName)
      await refreshTree()
      return true
    } catch (e) {
      console.error('[documentLibrary] 重命名标签失败:', e)
      return false
    }
  }

  async function removeTag(name: string): Promise<boolean> {
    try {
      await libraryApi.deleteTag(name)
      const map = new Map(docMeta.value)
      for (const [id, meta] of map) {
        if (!meta.tags.includes(name)) continue
        map.set(id, { ...meta, tags: meta.tags.filter(t => t !== name) })
      }
      docMeta.value = map
      selectedTags.value = selectedTags.value.filter(t => t !== name)
      await refreshTree()
      return true
    } catch (e) {
      console.error('[documentLibrary] 删除标签失败:', e)
      return false
    }
  }

  // ==================== localStorage 迁移 ====================

  /**
   * 把旧版只存在浏览器里的标签/置顶/归档一次性导入后端。
   * 幂等：后端只写入"仍是干净状态"的文档；本地打标记避免重复请求。
   * 旧 key 保留不删，便于出问题时人工排查。
   */
  async function migrateFromLocalStorage(): Promise<void> {
    try {
      if (localStorage.getItem(MIGRATED_KEY)) return
      const raw = localStorage.getItem(LEGACY_META_KEY)
      if (!raw) {
        localStorage.setItem(MIGRATED_KEY, '1')
        return
      }
      const parsed = JSON.parse(raw)
      if (!Array.isArray(parsed) || !parsed.length) {
        localStorage.setItem(MIGRATED_KEY, '1')
        return
      }
      const items = parsed
        .map((m: Record<string, unknown>) => ({
          sessionId: (m.fileId as string) || (m.sessionId as string) || '',
          tags: Array.isArray(m.tags) ? m.tags : [],
          pinned: !!m.pinned,
          archived: !!m.archived,
        }))
        .filter(m => m.sessionId)
      if (!items.length) {
        localStorage.setItem(MIGRATED_KEY, '1')
        return
      }
      const result = await libraryApi.importLocalMeta(items)
      localStorage.setItem(MIGRATED_KEY, '1')
      console.info(`[documentLibrary] 旧标签迁移完成：导入 ${result.imported}，跳过 ${result.skipped}`)
    } catch (e) {
      // 失败不写标记，下次进入再试
      console.error('[documentLibrary] 迁移旧标签失败:', e)
    }
  }

  return {
    // state
    folders,
    tags,
    uncategorizedCount,
    archivedCount,
    totalCount,
    docMeta,
    loading,
    loaded,
    scope,
    selectedFolderId,
    selectedTags,
    includeSubfolders,

    // getters
    folderTree,
    folderMap,
    allTagNames,
    folderName,
    descendantIds,
    getMeta,
    getTags,
    isPinned,
    isArchived,
    filterDocuments,

    // 加载
    ensureLoaded,
    refreshTree,
    syncSessions,
    forgetDocument,

    // 展开
    isExpanded,
    toggleExpanded,
    expandFolder,

    // 筛选
    selectScope,
    selectFolder,
    toggleTag,
    clearTagFilter,

    // 文件夹
    createFolder,
    renameFolder,
    setFolderColor,
    moveFolder,
    removeFolder,

    // 文档
    setDocumentFolder,
    setDocumentTags,
    setPinned,
    togglePin,
    setArchived,
    toggleArchive,

    // 标签
    renameTag,
    removeTag,

    // 迁移
    migrateFromLocalStorage,
  }
})
