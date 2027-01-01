/**
 * useAttachments - Composable for managing chat attachments
 *
 * Aligned with Cherry Studio's attachment handling:
 * - Broad image support (any image/* MIME)
 * - PDF, text, code files
 * - Chinese error messages
 * - Paste & drag-drop ready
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

/** Text MIME types recognised without relying on extension */
const TEXT_MIME_TYPES = new Set([
  'text/plain', 'text/csv', 'text/markdown', 'text/html', 'text/xml',
  'application/json', 'application/xml', 'application/javascript',
  'application/x-yaml', 'application/x-sh',
])

/** Extensions treated as text / code (Cherry Studio style – broad coverage) */
const TEXT_EXTS = /\.(txt|md|csv|json|py|js|jsx|ts|tsx|yaml|yml|log|xml|html|htm|css|scss|less|sh|bash|zsh|bat|cmd|ps1|c|cpp|h|hpp|java|kt|go|rs|rb|php|swift|r|sql|lua|toml|ini|cfg|conf|env|gitignore|dockerfile)$/i

const MAX_IMAGE_SIZE = 50 * 1024 * 1024   // 50 MB
const MAX_PDF_SIZE = 200 * 1024 * 1024    // 200 MB
const MAX_TEXT_SIZE = 10 * 1024 * 1024    // 10 MB
const MAX_ATTACHMENTS = 10

/**
 * Detect attachment type – aligned with Cherry Studio:
 * 1. Any image/* MIME → image (not just png/jpeg/gif/webp)
 * 2. PDF by MIME or extension
 * 3. Text/code by MIME set or extension regex
 */
function getAttachmentType(file: File): AttachmentType {
  // Cherry Studio: file.type.startsWith('image/')
  if (file.type.startsWith('image/')) return 'image'
  if (file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')) return 'pdf'
  if (TEXT_MIME_TYPES.has(file.type) || TEXT_EXTS.test(file.name)) return 'text'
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

/** Previews keep the data URL. The attachment API takes just its base64 payload. */
export function attachmentBase64(value: string): string {
  return value.replace(/^data:[^,]*;base64,/i, '')
}

function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      resolve(attachmentBase64(reader.result as string))
    }
    reader.onerror = reject
    reader.readAsDataURL(file)
  })
}

function getMaxSizeForType(type: AttachmentType): number {
  switch (type) {
    case 'image': return MAX_IMAGE_SIZE
    case 'pdf': return MAX_PDF_SIZE
    case 'text': return MAX_TEXT_SIZE
    default: return MAX_TEXT_SIZE
  }
}

/** Threshold for switching from base64 to server upload (10 MB) */
const UPLOAD_THRESHOLD = 10 * 1024 * 1024

/**
 * Upload a large file to the server via multipart/form-data
 */
async function uploadFileToServer(file: File): Promise<{
  serverPath: string
  name: string
  type: string
  mimeType: string
  size: number
}> {
  const formData = new FormData()
  formData.append('file', file)

  const response = await fetch('/api/pdf-chat/attachments/upload', {
    method: 'POST',
    body: formData,
  })

  if (!response.ok) {
    const detail = await response.text()
    throw new Error(`Upload failed: ${response.status} ${detail}`)
  }

  const result = await response.json()
  return {
    serverPath: result.server_path,
    name: result.name,
    type: result.type,
    mimeType: result.mime_type,
    size: result.size,
  }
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
      error.value = `最多添加 ${MAX_ATTACHMENTS} 个附件`
      return false
    }

    const type = getAttachmentType(file)
    if (type === 'unknown') {
      const ext = file.name.includes('.') ? file.name.split('.').pop() : file.type || '未知'
      error.value = `不支持的文件类型: .${ext}`
      return false
    }

    const maxSize = getMaxSizeForType(type)
    if (file.size > maxSize) {
      error.value = `文件过大（${type} 类型最大 ${maxSize / 1024 / 1024}MB）`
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
   * Handle paste event — extract images and files from clipboard (Cherry Studio style)
   */
  async function handlePaste(event: ClipboardEvent): Promise<boolean> {
    const items = event.clipboardData?.items
    if (!items) return false

    let handled = false
    for (const item of Array.from(items)) {
      // Images from clipboard (screenshot paste, etc.)
      if (item.type.startsWith('image/')) {
        const file = item.getAsFile()
        if (file) {
          await addFile(file)
          handled = true
        }
      }
      // Files from clipboard (copy-paste from file explorer)
      else if (item.kind === 'file') {
        const file = item.getAsFile()
        if (file && getAttachmentType(file) !== 'unknown') {
          await addFile(file)
          handled = true
        }
      }
    }
    return handled
  }

  /**
   * Get all attachments ready for sending.
   * Small files (<10MB) are sent as base64, large files are uploaded to server first.
   */
  async function getAttachmentsForSend(): Promise<Array<{
    name: string
    type: AttachmentType
    mimeType: string
    base64?: string
    serverPath?: string
    size?: number
  }>> {
    const results = []
    for (const att of attachments.value) {
      if (att.file.size > UPLOAD_THRESHOLD) {
        // Large file: upload to server via multipart
        try {
          const uploaded = await uploadFileToServer(att.file)
          results.push({
            name: uploaded.name,
            type: att.type,
            mimeType: uploaded.mimeType,
            serverPath: uploaded.serverPath,
            size: uploaded.size,
          })
        } catch (e) {
          console.error(`Failed to upload ${att.name}:`, e)
          error.value = `上传失败: ${att.name}`
        }
      } else {
        // Small file: send as base64
        const base64 = att.base64 || await readFileAsBase64(att.file)
        results.push({
          name: att.name,
          type: att.type,
          mimeType: att.file.type,
          base64,
          size: att.file.size,
        })
      }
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
