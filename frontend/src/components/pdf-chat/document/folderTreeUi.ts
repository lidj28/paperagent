/**
 * 文件夹树的纯 UI 状态（折叠、拖拽负载、重命名/新建中的节点、右键菜单）。
 *
 * 递归组件 FolderNode 层层往下传 props / 往上冒泡事件太啰嗦，
 * 这些状态又只在 FolderTree + FolderNode + DocumentList 之间共享，
 * 所以放在模块级单例里，不进 pinia。
 */
import { reactive } from 'vue'

const SECTION_KEY = 'pdfchat_doc_tree_open'

export interface DragPayload {
  /** document = 文档卡片；folder = 文件夹节点 */
  type: 'document' | 'folder'
  id: string
}

export const folderUi = reactive({
  /** "文件夹"分区是否展开（折叠后只剩 全部/未分类/已归档 三个入口） */
  foldersOpen: localStorage.getItem(SECTION_KEY) !== '0',

  /** 正在重命名的文件夹 */
  renamingId: null as string | null,
  renameValue: '',

  /** 正在新建子文件夹的父级（null = 根级）；creating=false 时无意义 */
  creating: false,
  createParentId: null as string | null,
  createValue: '',

  /** 当前拖拽负载；dragover 时读不到 dataTransfer 的内容，只能靠它判断能否放下 */
  dragging: null as DragPayload | null,
  /** 高亮的放置目标：文件夹 id / 'root' / 'uncategorized' */
  dragOverId: null as string | null,

  /** 文件夹右键菜单 */
  menu: {
    visible: false,
    x: 0,
    y: 0,
    folderId: '',
  },
})

function persistSection(): void {
  try {
    localStorage.setItem(SECTION_KEY, folderUi.foldersOpen ? '1' : '0')
  } catch {
    /* 隐私模式下写不了就算了，只是个 UI 偏好 */
  }
}

export function toggleFolderSection(): void {
  folderUi.foldersOpen = !folderUi.foldersOpen
  if (!folderUi.foldersOpen) cancelCreateFolder()
  persistSection()
}

/** 展开"文件夹"分区（新建文件夹前调用，避免建完看不见） */
export function openFolderSection(): void {
  if (folderUi.foldersOpen) return
  folderUi.foldersOpen = true
  persistSection()
}

export function startCreateFolder(parentId: string | null): void {
  openFolderSection()
  folderUi.creating = true
  folderUi.createParentId = parentId
  folderUi.createValue = ''
}

export function cancelCreateFolder(): void {
  folderUi.creating = false
  folderUi.createParentId = null
  folderUi.createValue = ''
}

export function startRenameFolder(folderId: string, current: string): void {
  folderUi.renamingId = folderId
  folderUi.renameValue = current
}

export function cancelRenameFolder(): void {
  folderUi.renamingId = null
  folderUi.renameValue = ''
}

export function closeFolderMenu(): void {
  folderUi.menu.visible = false
  folderUi.menu.folderId = ''
}

export function resetDrag(): void {
  folderUi.dragging = null
  folderUi.dragOverId = null
}
