/**
 * Export Service
 *
 * Handles conversation export to various formats.
 * Based on Cherry-Studio's export utilities.
 */

import type { Message } from '@/types/message'

// ==================== Types ====================

export type ExportFormat = 'markdown' | 'json' | 'html' | 'pdf' | 'txt'

export interface ExportOptions {
  format: ExportFormat
  includeMetadata?: boolean
  includeTimestamps?: boolean
  includeThinking?: boolean
  title?: string
}

export interface ExportResult {
  content: string
  filename: string
  mimeType: string
}

// ==================== Export Functions ====================

/**
 * Export messages to Markdown
 */
export function exportToMarkdown(messages: Message[], options: ExportOptions = { format: 'markdown' }): ExportResult {
  const lines: string[] = []

  if (options.title) {
    lines.push(`# ${options.title}`)
    lines.push('')
  }

  if (options.includeMetadata) {
    lines.push(`> Exported at: ${new Date().toISOString()}`)
    lines.push(`> Messages: ${messages.length}`)
    lines.push('')
  }

  for (const message of messages) {
    const role = message.role === 'user' ? '👤 User' : '🤖 Assistant'
    const timestamp = options.includeTimestamps
      ? ` (${new Date(message.createdAt).toLocaleString()})`
      : ''

    lines.push(`## ${role}${timestamp}`)
    lines.push('')

    // Handle message blocks
    for (const block of message.blocks) {
      switch (block.type) {
        case 'text':
          lines.push(block.content || '')
          break
        case 'code':
          lines.push('```' + (block.language || ''))
          lines.push(block.content || '')
          lines.push('```')
          break
        case 'thinking':
          if (options.includeThinking) {
            lines.push('<details>')
            lines.push('<summary>💭 Thinking</summary>')
            lines.push('')
            lines.push(block.content || '')
            lines.push('')
            lines.push('</details>')
          }
          break
      }
      lines.push('')
    }

    lines.push('---')
    lines.push('')
  }

  return {
    content: lines.join('\n'),
    filename: `chat-export-${Date.now()}.md`,
    mimeType: 'text/markdown',
  }
}

/**
 * Export messages to JSON
 */
export function exportToJson(messages: Message[], options: ExportOptions = { format: 'json' }): ExportResult {
  const data = {
    title: options.title,
    exportedAt: new Date().toISOString(),
    messageCount: messages.length,
    messages: messages.map(m => ({
      id: m.id,
      role: m.role,
      blocks: m.blocks,
      createdAt: m.createdAt,
      ...(options.includeMetadata ? { metadata: m.metadata } : {}),
    })),
  }

  return {
    content: JSON.stringify(data, null, 2),
    filename: `chat-export-${Date.now()}.json`,
    mimeType: 'application/json',
  }
}

/**
 * Export messages to plain text
 */
export function exportToText(messages: Message[], options: ExportOptions = { format: 'txt' }): ExportResult {
  const lines: string[] = []

  if (options.title) {
    lines.push(options.title)
    lines.push('='.repeat(options.title.length))
    lines.push('')
  }

  for (const message of messages) {
    const role = message.role === 'user' ? 'User' : 'Assistant'
    lines.push(`[${role}]`)

    for (const block of message.blocks) {
      if (block.type === 'text' || block.type === 'code') {
        lines.push(block.content || '')
      }
    }

    lines.push('')
    lines.push('-'.repeat(40))
    lines.push('')
  }

  return {
    content: lines.join('\n'),
    filename: `chat-export-${Date.now()}.txt`,
    mimeType: 'text/plain',
  }
}

/**
 * Export messages to HTML
 */
export function exportToHtml(messages: Message[], options: ExportOptions = { format: 'html' }): ExportResult {
  const html = `<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>${options.title || 'Chat Export'}</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; }
    .message { margin: 20px 0; padding: 15px; border-radius: 8px; }
    .user { background: #e3f2fd; }
    .assistant { background: #f5f5f5; }
    .role { font-weight: bold; margin-bottom: 10px; }
    pre { background: #263238; color: #fff; padding: 15px; border-radius: 4px; overflow-x: auto; }
    code { font-family: 'Fira Code', monospace; }
  </style>
</head>
<body>
  <h1>${options.title || 'Chat Export'}</h1>
  ${messages.map(m => `
    <div class="message ${m.role}">
      <div class="role">${m.role === 'user' ? '👤 User' : '🤖 Assistant'}</div>
      ${m.blocks.map(b => {
        if (b.type === 'text') return `<p>${escapeHtml(b.content || '')}</p>`
        if (b.type === 'code') return `<pre><code>${escapeHtml(b.content || '')}</code></pre>`
        return ''
      }).join('')}
    </div>
  `).join('')}
</body>
</html>`

  return {
    content: html,
    filename: `chat-export-${Date.now()}.html`,
    mimeType: 'text/html',
  }
}

/**
 * Escape HTML special characters
 */
function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;')
}

/**
 * Main export function
 */
export function exportMessages(messages: Message[], options: ExportOptions): ExportResult {
  switch (options.format) {
    case 'markdown':
      return exportToMarkdown(messages, options)
    case 'json':
      return exportToJson(messages, options)
    case 'html':
      return exportToHtml(messages, options)
    case 'txt':
      return exportToText(messages, options)
    default:
      throw new Error(`Unsupported export format: ${options.format}`)
  }
}

/**
 * Download export result as file
 */
export function downloadExport(result: ExportResult): void {
  const blob = new Blob([result.content], { type: result.mimeType })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = result.filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}
