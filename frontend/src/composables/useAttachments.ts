/**
 * useAttachments - Composable for managing chat attachments
 *
 * Supports: images (png/jpg/gif/webp), PDFs, text files
 * Provides: add, remove, clear, paste handling, file reading
 */
import { ref, computed } from 'vue'

export interface Attachment {
  id: string
  file: File
  name: string
  type: AttachmentType
  size: number
  /** Data URL for preview (images only) */
  preview?: string
  /** Base64-encoded content for sending */
  base64?: string
}

export type AttachmentType = 'image' | 'pdf' | 'text' | 'unknown'

const IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp']
const TEXT_TYPES = ['text/plain', 'text/csv', 'text/markdown', 'application/json']
const MAX_FILE_SIZE = 20 * 1024 * 1024 // 20 MB
const MAX_ATTACHMENTS = 10

function getAttachmentType(file: File): AttachmentType {
  if (IMAGE_TYPES.includes(file.type)) return 'image'
  if (file.type === 'application/pdf' || file.name.endsWith('.pdf')) return 'pdf'
  if (TEXT_TYPES.includes(file.type) || /\.(txt|md|csv|json|py|js|ts|yaml|yml|log)$/i.test(file.name)) return 'text'
  return 'unknown'
}

function readFileAsDataURL(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result as string)
    reader.onerror = reject
    reader.readAsDataURL(file)
  })
}

function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const result = reader.result as string
      // Strip data URL prefix to get pure base64
      const base64 = result.split(',')[1] || result
      resolve(base64)
    }
    reader.onerror = reject
    reader.readAsDataURL(file)
  })
}

export function useAttachments() {
  const attachments = ref<Attachment[]>([])
  const error = ref<string | null>(null)

  const hasAttachments = computed(() => attachments.value.length > 0)
  const imageAttachments = computed(() => attachments.value.filter(a => a.type === 'image'))
  const fileAttachments = computed(() => attachments.value.filter(a => a.type !== 'image'))

  async function addFile(file: File): Promise<boolean> {
    error.value = null

    if (attachments.value.length >= MAX_ATTACHMENTS) {
      error.value = `Maximum ${MAX_ATTACHMENTS} attachments allowed`
      return false
    }

    if (file.size > MAX_FILE_SIZE) {
      error.value = `File too large (max ${MAX_FILE_SIZE / 1024 / 1024}MB)`
      return false
    }

    const type = getAttachmentType(file)
    if (type === 'unknown') {
      error.value = 'Unsupported file type'
      return false
    }

    const attachment: Attachment = {
      id: `att-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      file,
      name: file.name,
      type,
      size: file.size,
    }

    // Generate preview for images
    if (type === 'image') {
      try {
        attachment.preview = await readFileAsDataURL(file)
      } catch {
        // Preview failed, still add the attachment
      }
    }

    attachments.value = [...attachments.value, attachment]
    return true
  }

  async function addFiles(files: FileList | File[]) {
    for (const file of Array.from(files)) {
      await addFile(file)
    }
  }

  function removeAttachment(id: string) {
    attachments.value = attachments.value.filter(a => a.id !== id)
  }

  function clearAttachments() {
    attachments.value = []
    error.value = null
  }

  /**
   * Handle paste event - extract images from clipboard
   */
  async function handlePaste(event: ClipboardEvent): Promise<boolean> {
    const items = event.clipboardData?.items
    if (!items) return false

    let handled = false
    for (const item of Array.from(items)) {
      if (item.type.startsWith('image/')) {
        const file = item.getAsFile()
        if (file) {
          await addFile(file)
          handled = true
        }
      }
    }
    return handled
  }

  /**
   * Get all attachments as base64-encoded data for sending
   */
  async function getAttachmentsForSend(): Promise<Array<{
    name: string
    type: AttachmentType
    mimeType: string
    base64: string
  }>> {
    const results = []
    for (const att of attachments.value) {
      const base64 = att.base64 || await readFileAsBase64(att.file)
      results.push({
        name: att.name,
        type: att.type,
        mimeType: att.file.type,
        base64,
      })
    }
    return results
  }

  function formatFileSize(bytes: number): string {
    if (bytes < 1024) return `${bytes}B`
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`
    return `${(bytes / (1024 * 1024)).toFixed(1)}MB`
  }

  return {
    attachments,
    error,
    hasAttachments,
    imageAttachments,
    fileAttachments,
    addFile,
    addFiles,
    removeAttachment,
    clearAttachments,
    handlePaste,
    getAttachmentsForSend,
    formatFileSize,
  }
}
