/**
 * PDF Session Metadata Store
 * Stores local metadata for PDF sessions (tags, archived status, etc.)
 * This supplements the backend session data stored in the database.
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

export interface PdfSessionMeta {
  sessionId: string
  tags: string[]
  archived: boolean
  archivedAt?: string
  pinned: boolean
  pinnedAt?: string
  notes?: string
}

const STORAGE_KEY = 'pdfchat_session_meta'

export const usePdfSessionMetaStore = defineStore('pdfSessionMeta', () => {
  // State
  const metadata = ref<Map<string, PdfSessionMeta>>(new Map())

  // Getters
  const allTags = computed(() => {
    const tags = new Set<string>()
    for (const meta of metadata.value.values()) {
      meta.tags.forEach(t => tags.add(t))
    }
    return Array.from(tags).sort()
  })

  const archivedSessionIds = computed(() => {
    return Array.from(metadata.value.values())
      .filter(m => m.archived)
      .map(m => m.sessionId)
  })

  const pinnedSessionIds = computed(() => {
    return Array.from(metadata.value.values())
      .filter(m => m.pinned)
      .map(m => m.sessionId)
  })

  // Methods
  function getMeta(sessionId: string): PdfSessionMeta {
    let meta = metadata.value.get(sessionId)
    if (!meta) {
      meta = {
        sessionId,
        tags: [],
        archived: false,
        pinned: false,
      }
      metadata.value.set(sessionId, meta)
    }
    return meta
  }

  function setTags(sessionId: string, tags: string[]): void {
    const meta = getMeta(sessionId)
    meta.tags = [...new Set(tags)]
    persist()
  }

  function addTags(sessionId: string, tags: string[]): void {
    const meta = getMeta(sessionId)
    meta.tags = [...new Set([...meta.tags, ...tags])]
    persist()
  }

  function removeTags(sessionId: string, tagsToRemove: string[]): void {
    const meta = getMeta(sessionId)
    meta.tags = meta.tags.filter(t => !tagsToRemove.includes(t))
    persist()
  }

  function archive(sessionId: string): void {
    const meta = getMeta(sessionId)
    meta.archived = true
    meta.archivedAt = new Date().toISOString()
    persist()
  }

  function unarchive(sessionId: string): void {
    const meta = getMeta(sessionId)
    meta.archived = false
    meta.archivedAt = undefined
    persist()
  }

  function isArchived(sessionId: string): boolean {
    return metadata.value.get(sessionId)?.archived || false
  }

  function pin(sessionId: string): void {
    const meta = getMeta(sessionId)
    meta.pinned = true
    meta.pinnedAt = new Date().toISOString()
    persist()
  }

  function unpin(sessionId: string): void {
    const meta = getMeta(sessionId)
    meta.pinned = false
    meta.pinnedAt = undefined
    persist()
  }

  function isPinned(sessionId: string): boolean {
    return metadata.value.get(sessionId)?.pinned || false
  }

  function togglePin(sessionId: string): boolean {
    const pinned = isPinned(sessionId)
    if (pinned) {
      unpin(sessionId)
    } else {
      pin(sessionId)
    }
    return !pinned
  }

  function setNotes(sessionId: string, notes: string): void {
    const meta = getMeta(sessionId)
    meta.notes = notes
    persist()
  }

  function deleteMeta(sessionId: string): void {
    metadata.value.delete(sessionId)
    persist()
  }

  function getSessionsWithTag(tag: string): string[] {
    return Array.from(metadata.value.values())
      .filter(m => m.tags.includes(tag))
      .map(m => m.sessionId)
  }

  function persist(): void {
    try {
      const data = Array.from(metadata.value.values())
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data))
    } catch (e) {
      console.error('Failed to persist PDF session metadata:', e)
    }
  }

  function load(): void {
    try {
      const data = localStorage.getItem(STORAGE_KEY)
      if (data) {
        const parsed: PdfSessionMeta[] = JSON.parse(data)
        metadata.value = new Map(parsed.map(m => [m.sessionId, m]))
      }
    } catch (e) {
      console.error('Failed to load PDF session metadata:', e)
    }
  }

  // Initialize
  load()

  return {
    // State
    metadata,

    // Getters
    allTags,
    archivedSessionIds,
    pinnedSessionIds,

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
    getSessionsWithTag,

    // Persistence
    persist,
    load,
  }
})
