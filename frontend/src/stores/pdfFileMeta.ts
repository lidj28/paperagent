/**
 * PDF File Metadata Store
 * Stores local metadata for PDF files (tags, archived status, pinned, etc.)
 * This supplements the backend data stored in the database.
 *
 * Note: In the backend, each PDF file is represented as a "session",
 * but conceptually we treat them as "files" for clearer UX.
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

export interface PdfFileMeta {
  fileId: string  // Maps to session_id in backend
  tags: string[]
  archived: boolean
  archivedAt?: string
  pinned: boolean
  pinnedAt?: string
  notes?: string
}

// Use same storage key for backward compatibility
const STORAGE_KEY = 'pdfchat_session_meta'

export const usePdfFileMetaStore = defineStore('pdfFileMeta', () => {
  // State
  const metadata = ref<Map<string, PdfFileMeta>>(new Map())

  // Getters
  const allTags = computed(() => {
    const tags = new Set<string>()
    for (const meta of metadata.value.values()) {
      meta.tags.forEach(t => tags.add(t))
    }
    return Array.from(tags).sort()
  })

  const archivedFileIds = computed(() => {
    return Array.from(metadata.value.values())
      .filter(m => m.archived)
      .map(m => m.fileId)
  })

  const pinnedFileIds = computed(() => {
    return Array.from(metadata.value.values())
      .filter(m => m.pinned)
      .map(m => m.fileId)
  })

  // Methods
  function getMeta(fileId: string): PdfFileMeta {
    let meta = metadata.value.get(fileId)
    if (!meta) {
      meta = {
        fileId,
        tags: [],
        archived: false,
        pinned: false,
      }
      metadata.value.set(fileId, meta)
    }
    return meta
  }

  function setTags(fileId: string, tags: string[]): void {
    const meta = getMeta(fileId)
    meta.tags = [...new Set(tags)]
    persist()
  }

  function addTags(fileId: string, tags: string[]): void {
    const meta = getMeta(fileId)
    meta.tags = [...new Set([...meta.tags, ...tags])]
    persist()
  }

  function removeTags(fileId: string, tagsToRemove: string[]): void {
    const meta = getMeta(fileId)
    meta.tags = meta.tags.filter(t => !tagsToRemove.includes(t))
    persist()
  }

  function archive(fileId: string): void {
    const meta = getMeta(fileId)
    meta.archived = true
    meta.archivedAt = new Date().toISOString()
    persist()
  }

  function unarchive(fileId: string): void {
    const meta = getMeta(fileId)
    meta.archived = false
    meta.archivedAt = undefined
    persist()
  }

  function isArchived(fileId: string): boolean {
    return metadata.value.get(fileId)?.archived || false
  }

  function pin(fileId: string): void {
    const meta = getMeta(fileId)
    meta.pinned = true
    meta.pinnedAt = new Date().toISOString()
    persist()
  }

  function unpin(fileId: string): void {
    const meta = getMeta(fileId)
    meta.pinned = false
    meta.pinnedAt = undefined
    persist()
  }

  function isPinned(fileId: string): boolean {
    return metadata.value.get(fileId)?.pinned || false
  }

  function togglePin(fileId: string): boolean {
    const pinned = isPinned(fileId)
    if (pinned) {
      unpin(fileId)
    } else {
      pin(fileId)
    }
    return !pinned
  }

  function setNotes(fileId: string, notes: string): void {
    const meta = getMeta(fileId)
    meta.notes = notes
    persist()
  }

  function deleteMeta(fileId: string): void {
    metadata.value.delete(fileId)
    persist()
  }

  function getFilesWithTag(tag: string): string[] {
    return Array.from(metadata.value.values())
      .filter(m => m.tags.includes(tag))
      .map(m => m.fileId)
  }

  function persist(): void {
    try {
      // Convert to legacy format for backward compatibility
      const data = Array.from(metadata.value.values()).map(m => ({
        sessionId: m.fileId,  // Store as sessionId for compatibility
        tags: m.tags,
        archived: m.archived,
        archivedAt: m.archivedAt,
        pinned: m.pinned,
        pinnedAt: m.pinnedAt,
        notes: m.notes,
      }))
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data))
    } catch (e) {
      console.error('Failed to persist PDF file metadata:', e)
    }
  }

  function load(): void {
    try {
      const data = localStorage.getItem(STORAGE_KEY)
      if (data) {
        const parsed = JSON.parse(data) as Array<{
          sessionId?: string
          fileId?: string
          tags: string[]
          archived: boolean
          archivedAt?: string
          pinned: boolean
          pinnedAt?: string
          notes?: string
        }>
        metadata.value = new Map(parsed.map(m => {
          const id = m.fileId || m.sessionId || ''
          return [id, {
            fileId: id,
            tags: m.tags || [],
            archived: m.archived || false,
            archivedAt: m.archivedAt,
            pinned: m.pinned || false,
            pinnedAt: m.pinnedAt,
            notes: m.notes,
          }]
        }))
      }
    } catch (e) {
      console.error('Failed to load PDF file metadata:', e)
    }
  }

  // Initialize
  load()

  return {
    // State
    metadata,

    // Getters
    allTags,
    archivedFileIds,
    pinnedFileIds,

    // Methods
    getMeta,
    setTags,
    addTags,
    removeTags,
    archive,
    unarchive,
    isArchived,
    pin,
    unpin,
    isPinned,
    togglePin,
    setNotes,
    deleteMeta,
    getFilesWithTag,

    // Persistence
    persist,
    load,
  }
})
