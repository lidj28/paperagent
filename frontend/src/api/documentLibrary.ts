/**
 * Document Library API - 文档库分级分类
 *
 * 分级 = 可嵌套文件夹树（单归属 folder_id）
 * 分类 = 标签（多归属 tags）
 * 后端：src/web/routes/document_library.py
 */
import api from './client'

// ==================== Types ====================

export interface FolderInfo {
  id: string
  name: string
  parent_id: string | null
  color: string
  icon: string
  sort_order: number
  created_at: string
  updated_at?: string
  /** 直属文档数（不含子文件夹，含归档），子树聚合在前端做 */
  doc_count: number
}

export interface TagInfo {
  name: string
  count: number
}

export interface LibraryTree {
  success: boolean
  folders: FolderInfo[]
  tags: TagInfo[]
  uncategorized_count: number
  archived_count: number
  total_count: number
}

export interface DocumentMeta {
  id: string
  folder_id: string | null
  tags: string[]
  pinned: boolean
  archived: boolean
}

// ==================== 文件夹 ====================

export async function getTree(): Promise<LibraryTree> {
  const response = await api.get('/document-library/tree')
  return response.data
}

export async function createFolder(payload: {
  name: string
  parent_id?: string | null
  color?: string
  icon?: string
}): Promise<{ success: boolean; folder: FolderInfo }> {
  const response = await api.post('/document-library/folders', payload)
  return response.data
}

export async function updateFolder(
  folderId: string,
  payload: {
    name?: string
    /** 移动到某个文件夹之下 */
    parent_id?: string | null
    /** 显式移到根级（与"不传 parent_id"区分） */
    move_to_root?: boolean
    color?: string
    icon?: string
    sort_order?: number
  }
): Promise<{ success: boolean; folder: FolderInfo }> {
  const response = await api.patch(`/document-library/folders/${folderId}`, payload)
  return response.data
}

export async function deleteFolder(folderId: string): Promise<{
  success: boolean
  deleted: string
  moved_to: string | null
  moved_folders: number
  moved_documents: number
}> {
  const response = await api.delete(`/document-library/folders/${folderId}`)
  return response.data
}

// ==================== 文档归属 ====================

export async function updateDocument(
  sessionId: string,
  payload: {
    folder_id?: string | null
    /** 移出文件夹（回到"未分类"） */
    clear_folder?: boolean
    tags?: string[]
    pinned?: boolean
    archived?: boolean
  }
): Promise<{ success: boolean; document: DocumentMeta }> {
  const response = await api.patch(`/document-library/documents/${sessionId}`, payload)
  return response.data
}

// ==================== 标签 ====================

// 标签名走请求体：可能含 "/"、空格等，放路径里会被路由切碎
export async function renameTag(
  oldName: string,
  newName: string
): Promise<{ success: boolean; affected: number }> {
  const response = await api.post('/document-library/tags/rename', {
    old_name: oldName,
    new_name: newName,
  })
  return response.data
}

export async function deleteTag(name: string): Promise<{ success: boolean; affected: number }> {
  const response = await api.post('/document-library/tags/delete', { name })
  return response.data
}

// ==================== 迁移 ====================

export async function importLocalMeta(
  items: Array<Record<string, unknown>>
): Promise<{ success: boolean; imported: number; skipped: number }> {
  const response = await api.post('/document-library/import-local', { items })
  return response.data
}
