/**
 * Export Service
 *
 * 对话导出服务 - 对标 Cherry-Studio 实现
 *
 * 功能：
 * 1. 多格式导出 (Markdown/HTML/JSON/TXT/Word)
 * 2. 引用处理 (移除/标准化为脚注)
 * 3. 思考过程导出 (可选)
 * 4. 工具调用导出 (可选)
 * 5. 文件下载与剪贴板复制
 */

import type {
  Message,
  MessageBlock,
  TextBlock,
  CodeBlock,
  ThinkingBlock,
  ToolCallBlock,
  ToolResultBlock,
  CitationBlock,
  WebSearchBlock,
  Citation,
  MessageBlockType,
} from '@/types/message'

// ==================== Types ====================

export type ExportFormat = 'markdown' | 'markdown_reason' | 'json' | 'html' | 'txt' | 'docx'

export type CitationMode = 'keep' | 'remove' | 'footnote'

export interface ExportOptions {
  format: ExportFormat
  /** 标题 */
  title?: string
  /** 包含元数据 (时间戳、模型信息) */
  includeMetadata?: boolean
  /** 包含时间戳 */
  includeTimestamps?: boolean
  /** 包含思考过程 */
  includeThinking?: boolean
  /** 包含工具调用 */
  includeToolCalls?: boolean
  /** 包含引用 */
  includeCitations?: boolean
  /** 引用处理模式 */
  citationMode?: CitationMode
  /** 强制使用 $ 包裹数学公式 */
  forceDollarMath?: boolean
}

export interface ExportResult {
  content: string
  filename: string
  mimeType: string
  /** 导出的消息数量 */
  messageCount: number
}

// ==================== Default Options ====================

const DEFAULT_OPTIONS: ExportOptions = {
  format: 'markdown',
  includeMetadata: false,
  includeTimestamps: true,
  includeThinking: false,
  includeToolCalls: false,
  includeCitations: true,
  citationMode: 'footnote',
  forceDollarMath: true,
}

// ==================== Citation Processing ====================

/**
 * 处理引用 - 移除或转换为脚注格式
 */
export function processCitations(content: string, mode: CitationMode): string {
  if (mode === 'keep') {
    return content
  }

  // 匹配内联引用格式: [<sup>1</sup>](url) 或 [[1]](url)
  const citationRegex = /\[(?:<sup>)?(\d+)(?:<\/sup>)?\]\(([^)]+)\)/g

  if (mode === 'remove') {
    // 移除所有引用
    return content.replace(citationRegex, '')
  }

  if (mode === 'footnote') {
    // 收集引用
    const citations: Array<{ number: string; url: string }> = []
    const processed = content.replace(citationRegex, (_, num, url) => {
      citations.push({ number: num, url })
      return `[^${num}]`
    })

    // 如果有引用，添加脚注部分
    if (citations.length > 0) {
      const footnotes = citations
        .map((c) => `[^${c.number}]: ${c.url}`)
        .join('\n')
      return `${processed}\n\n---\n\n${footnotes}`
    }

    return processed
  }

  return content
}

/**
 * 格式化引用块为 Markdown 脚注
 */
export function formatCitationsAsFootnotes(citations: Citation[]): string {
  if (!citations || citations.length === 0) return ''

  const lines = citations.map((c) => {
    const title = c.title || 'Reference'
    const url = c.url || ''
    return `[^${c.number}]: [${title}](${url})`
  })

  return `\n\n---\n\n**References:**\n\n${lines.join('\n')}`
}

// ==================== Math Formula Processing ====================

/**
 * 转换数学公式为 $ 包裹格式
 */
export function convertMathFormula(content: string): string {
  // 转换 \[ ... \] 为 $$ ... $$
  let result = content.replace(/\\\[([\s\S]*?)\\\]/g, '$$$$1$$')

  // 转换 \( ... \) 为 $ ... $
  result = result.replace(/\\\(([\s\S]*?)\\\)/g, '$$$1$$')

  return result
}

// ==================== Content Extraction ====================

/**
 * 获取消息的主要文本内容
 */
export function getMainTextContent(message: Message): string {
  return message.blocks
    .filter((b): b is TextBlock => b.type === ('text' as MessageBlockType))
    .map((b) => b.content)
    .join('\n\n')
}

/**
 * 获取消息的思考内容
 */
export function getThinkingContent(message: Message): string {
  return message.blocks
    .filter((b): b is ThinkingBlock => b.type === ('thinking' as MessageBlockType))
    .map((b) => b.content)
    .join('\n\n')
}

/**
 * 获取消息的引用内容
 */
export function getCitationContent(message: Message): Citation[] {
  const citationBlocks = message.blocks.filter(
    (b): b is CitationBlock => b.type === ('citation' as MessageBlockType)
  )
  return citationBlocks.flatMap((b) => b.citations)
}

/**
 * 获取消息的代码块
 */
export function getCodeBlocks(message: Message): CodeBlock[] {
  return message.blocks.filter(
    (b): b is CodeBlock => b.type === ('code' as MessageBlockType)
  )
}

/**
 * 获取消息的工具调用
 */
export function getToolCalls(message: Message): ToolCallBlock[] {
  return message.blocks.filter(
    (b): b is ToolCallBlock => b.type === ('tool_call' as MessageBlockType)
  )
}

/**
 * 获取消息的工具结果
 */
export function getToolResults(message: Message): ToolResultBlock[] {
  return message.blocks.filter(
    (b): b is ToolResultBlock => b.type === ('tool_result' as MessageBlockType)
  )
}

// ==================== Message to Markdown ====================

/**
 * 单条消息转 Markdown
 */
export function messageToMarkdown(
  message: Message,
  options: Partial<ExportOptions> = {}
): string {
  const opts = { ...DEFAULT_OPTIONS, ...options }
  const lines: string[] = []

  // 角色标题
  const role = message.role === 'user' ? '👤 User' : '🤖 Assistant'
  const timestamp = opts.includeTimestamps
    ? ` (${new Date(message.createdAt).toLocaleString()})`
    : ''
  lines.push(`## ${role}${timestamp}`)
  lines.push('')

  // 模型信息
  if (opts.includeMetadata && message.model) {
    lines.push(`> Model: ${message.model.name}`)
    lines.push('')
  }

  // 思考过程
  if (opts.includeThinking) {
    const thinking = getThinkingContent(message)
    if (thinking) {
      lines.push('<details>')
      lines.push('<summary>💭 Thinking Process</summary>')
      lines.push('')
      lines.push(thinking)
      lines.push('')
      lines.push('</details>')
      lines.push('')
    }
  }

  // 处理所有块
  for (const block of message.blocks) {
    const blockContent = blockToMarkdown(block, opts)
    if (blockContent) {
      lines.push(blockContent)
      lines.push('')
    }
  }

  // 引用脚注
  if (opts.includeCitations && opts.citationMode === 'footnote') {
    const citations = getCitationContent(message)
    if (citations.length > 0) {
      lines.push(formatCitationsAsFootnotes(citations))
    }
  }

  // Token 使用
  if (opts.includeMetadata && message.usage) {
    lines.push('')
    lines.push(`> Tokens: ${message.usage.totalTokens} (prompt: ${message.usage.promptTokens}, completion: ${message.usage.completionTokens})`)
  }

  lines.push('---')
  lines.push('')

  return lines.join('\n')
}

/**
 * 单个块转 Markdown
 */
function blockToMarkdown(block: MessageBlock, options: ExportOptions): string {
  switch (block.type) {
    case 'text': {
      let content = (block as TextBlock).content || ''
      if (options.citationMode && options.citationMode !== 'keep') {
        content = processCitations(content, options.citationMode)
      }
      if (options.forceDollarMath) {
        content = convertMathFormula(content)
      }
      return content
    }

    case 'code': {
      const codeBlock = block as CodeBlock
      const lang = codeBlock.language || ''
      const filename = codeBlock.filename ? ` (${codeBlock.filename})` : ''
      return `\`\`\`${lang}${filename}\n${codeBlock.content || ''}\n\`\`\``
    }

    case 'thinking': {
      // 思考块在上面单独处理
      return ''
    }

    case 'tool_call': {
      if (!options.includeToolCalls) return ''
      const toolCall = block as ToolCallBlock
      return `**🔧 Tool Call: ${toolCall.toolName}**\n\`\`\`json\n${JSON.stringify(toolCall.arguments, null, 2)}\n\`\`\``
    }

    case 'tool_result': {
      if (!options.includeToolCalls) return ''
      const toolResult = block as ToolResultBlock
      const content = typeof toolResult.content === 'string'
        ? toolResult.content
        : JSON.stringify(toolResult.content, null, 2)
      const status = toolResult.isError ? '❌' : '✅'
      return `**${status} Tool Result: ${toolResult.toolName}**\n\`\`\`\n${content}\n\`\`\``
    }

    case 'web_search': {
      const webSearch = block as WebSearchBlock
      const results = webSearch.results
        .map((r, i) => `${i + 1}. [${r.title}](${r.url})`)
        .join('\n')
      return `**🔍 Web Search: ${webSearch.query}**\n\n${results}`
    }

    case 'citation': {
      // 引用在消息级别处理
      return ''
    }

    case 'image': {
      const img = block as any
      return `![${img.alt || 'Image'}](${img.url})`
    }

    case 'error': {
      const err = block as any
      return `> ⚠️ Error: ${err.content}`
    }

    default:
      return ''
  }
}

// ==================== Batch Export ====================

/**
 * 多条消息转 Markdown
 */
export function messagesToMarkdown(
  messages: Message[],
  options: Partial<ExportOptions> = {}
): string {
  const opts = { ...DEFAULT_OPTIONS, ...options }
  const lines: string[] = []

  // 标题
  if (opts.title) {
    lines.push(`# ${opts.title}`)
    lines.push('')
  }

  // 元数据
  if (opts.includeMetadata) {
    lines.push(`> Exported at: ${new Date().toISOString()}`)
    lines.push(`> Messages: ${messages.length}`)
    lines.push('')
  }

  // 消息内容
  for (const message of messages) {
    lines.push(messageToMarkdown(message, opts))
  }

  return lines.join('\n')
}

/**
 * 多条消息转纯文本
 */
export function messagesToPlainText(messages: Message[]): string {
  const lines: string[] = []

  for (const message of messages) {
    const role = message.role === 'user' ? 'User' : 'Assistant'
    lines.push(`[${role}]`)

    const text = getMainTextContent(message)
    // 移除 Markdown 格式
    const plainText = text
      .replace(/\*\*(.*?)\*\*/g, '$1')  // 粗体
      .replace(/\*(.*?)\*/g, '$1')       // 斜体
      .replace(/`(.*?)`/g, '$1')         // 行内代码
      .replace(/\[(.*?)\]\(.*?\)/g, '$1') // 链接
      .replace(/^#+\s*/gm, '')           // 标题
      .replace(/^>\s*/gm, '')            // 引用

    lines.push(plainText)
    lines.push('')
    lines.push('-'.repeat(40))
    lines.push('')
  }

  return lines.join('\n')
}

// ==================== Export to Formats ====================

/**
 * 导出为 Markdown
 */
export function exportToMarkdown(
  messages: Message[],
  options: Partial<ExportOptions> = {}
): ExportResult {
  const content = messagesToMarkdown(messages, options)
  const timestamp = formatTimestamp(new Date())

  return {
    content,
    filename: `chat-export-${timestamp}.md`,
    mimeType: 'text/markdown',
    messageCount: messages.length,
  }
}

/**
 * 导出为 JSON
 */
export function exportToJson(
  messages: Message[],
  options: Partial<ExportOptions> = {}
): ExportResult {
  const data = {
    title: options.title,
    exportedAt: new Date().toISOString(),
    messageCount: messages.length,
    options: {
      includeThinking: options.includeThinking,
      includeToolCalls: options.includeToolCalls,
    },
    messages: messages.map((m) => ({
      id: m.id,
      role: m.role,
      content: getMainTextContent(m),
      blocks: m.blocks,
      model: m.model,
      usage: m.usage,
      createdAt: m.createdAt,
    })),
  }

  const timestamp = formatTimestamp(new Date())

  return {
    content: JSON.stringify(data, null, 2),
    filename: `chat-export-${timestamp}.json`,
    mimeType: 'application/json',
    messageCount: messages.length,
  }
}

/**
 * 导出为纯文本
 */
export function exportToText(
  messages: Message[],
  options: Partial<ExportOptions> = {}
): ExportResult {
  const lines: string[] = []

  if (options.title) {
    lines.push(options.title)
    lines.push('='.repeat(options.title.length))
    lines.push('')
  }

  lines.push(messagesToPlainText(messages))

  const timestamp = formatTimestamp(new Date())

  return {
    content: lines.join('\n'),
    filename: `chat-export-${timestamp}.txt`,
    mimeType: 'text/plain',
    messageCount: messages.length,
  }
}

/**
 * 导出为 HTML
 */
export function exportToHtml(
  messages: Message[],
  options: Partial<ExportOptions> = {}
): ExportResult {
  const title = options.title || 'Chat Export'
  const timestamp = formatTimestamp(new Date())

  const messagesHtml = messages
    .map((m) => {
      const role = m.role === 'user' ? '👤 User' : '🤖 Assistant'
      const roleClass = m.role
      const time = options.includeTimestamps
        ? `<span class="timestamp">${new Date(m.createdAt).toLocaleString()}</span>`
        : ''

      const blocksHtml = m.blocks
        .map((b) => {
          if (b.type === 'text') {
            return `<div class="text">${escapeHtml((b as TextBlock).content || '')}</div>`
          }
          if (b.type === 'code') {
            const code = b as CodeBlock
            return `<pre><code class="language-${code.language || ''}">${escapeHtml(code.content || '')}</code></pre>`
          }
          if (b.type === 'thinking' && options.includeThinking) {
            return `<details class="thinking"><summary>💭 Thinking</summary><p>${escapeHtml((b as ThinkingBlock).content || '')}</p></details>`
          }
          return ''
        })
        .filter(Boolean)
        .join('\n')

      return `
        <div class="message ${roleClass}">
          <div class="header">
            <span class="role">${role}</span>
            ${time}
          </div>
          <div class="content">${blocksHtml}</div>
        </div>
      `
    })
    .join('\n')

  const html = `<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>${escapeHtml(title)}</title>
  <style>
    * { box-sizing: border-box; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
      max-width: 800px;
      margin: 0 auto;
      padding: 20px;
      background: #f5f5f5;
      color: #333;
      line-height: 1.6;
    }
    h1 {
      color: #1a1a2e;
      border-bottom: 2px solid #00f2ff;
      padding-bottom: 10px;
    }
    .message {
      margin: 20px 0;
      padding: 16px;
      border-radius: 12px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.1);
    }
    .message.user {
      background: linear-gradient(135deg, #e3f2fd 0%, #bbdefb 100%);
    }
    .message.assistant {
      background: #fff;
    }
    .header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 12px;
      padding-bottom: 8px;
      border-bottom: 1px solid rgba(0,0,0,0.1);
    }
    .role {
      font-weight: 600;
      font-size: 14px;
    }
    .timestamp {
      font-size: 12px;
      color: #666;
    }
    .content {
      white-space: pre-wrap;
    }
    .text {
      margin: 8px 0;
    }
    pre {
      background: #1a1a2e;
      color: #e0e0e0;
      padding: 16px;
      border-radius: 8px;
      overflow-x: auto;
      font-size: 14px;
    }
    code {
      font-family: 'Fira Code', 'Consolas', 'Monaco', monospace;
    }
    details.thinking {
      background: #fff3cd;
      padding: 12px;
      border-radius: 8px;
      margin: 12px 0;
    }
    details.thinking summary {
      cursor: pointer;
      font-weight: 600;
    }
    @media print {
      body { background: white; }
      .message { box-shadow: none; border: 1px solid #ddd; }
    }
  </style>
</head>
<body>
  <h1>${escapeHtml(title)}</h1>
  ${messagesHtml}
  <footer style="text-align: center; color: #666; margin-top: 40px; font-size: 12px;">
    Exported at ${new Date().toLocaleString()} | ${messages.length} messages
  </footer>
</body>
</html>`

  return {
    content: html,
    filename: `chat-export-${timestamp}.html`,
    mimeType: 'text/html',
    messageCount: messages.length,
  }
}

// ==================== Main Export Function ====================

/**
 * 主导出函数
 */
export function exportMessages(
  messages: Message[],
  options: Partial<ExportOptions> = {}
): ExportResult {
  const opts = { ...DEFAULT_OPTIONS, ...options }

  switch (opts.format) {
    case 'markdown':
      return exportToMarkdown(messages, { ...opts, includeThinking: false })
    case 'markdown_reason':
      return exportToMarkdown(messages, { ...opts, includeThinking: true })
    case 'json':
      return exportToJson(messages, opts)
    case 'html':
      return exportToHtml(messages, opts)
    case 'txt':
      return exportToText(messages, opts)
    case 'docx':
      // Word 导出需要后端支持，返回 Markdown 让后端转换
      return exportToMarkdown(messages, opts)
    default:
      throw new Error(`Unsupported export format: ${opts.format}`)
  }
}

// ==================== Download & Copy ====================

/**
 * 下载导出结果为文件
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

/**
 * 复制导出内容到剪贴板
 */
export async function copyExportToClipboard(result: ExportResult): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(result.content)
    return true
  } catch (error) {
    console.error('Failed to copy to clipboard:', error)
    // Fallback
    const textarea = document.createElement('textarea')
    textarea.value = result.content
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    document.body.appendChild(textarea)
    textarea.select()
    const success = document.execCommand('copy')
    document.body.removeChild(textarea)
    return success
  }
}

/**
 * 复制单条消息为 Markdown
 */
export async function copyMessageAsMarkdown(
  message: Message,
  options: Partial<ExportOptions> = {}
): Promise<boolean> {
  const content = messageToMarkdown(message, options)
  return copyExportToClipboard({
    content,
    filename: '',
    mimeType: 'text/markdown',
    messageCount: 1,
  })
}

/**
 * 复制单条消息为纯文本
 */
export async function copyMessageAsPlainText(message: Message): Promise<boolean> {
  const content = getMainTextContent(message)
  return copyExportToClipboard({
    content,
    filename: '',
    mimeType: 'text/plain',
    messageCount: 1,
  })
}

// ==================== Utility Functions ====================

/**
 * 转义 HTML 特殊字符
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
 * 格式化时间戳为文件名安全格式
 */
function formatTimestamp(date: Date): string {
  return date
    .toISOString()
    .replace(/[:.]/g, '-')
    .replace('T', '_')
    .slice(0, 19)
}

/**
 * 移除文件名中的特殊字符
 */
export function sanitizeFilename(filename: string): string {
  return filename
    .replace(/[<>:"/\\|?*]/g, '')
    .replace(/\s+/g, '_')
    .slice(0, 200)
}

// ==================== Export State Management ====================

let isExporting = false

/**
 * 获取导出状态
 */
export function getExportState(): boolean {
  return isExporting
}

/**
 * 设置导出状态
 */
export function setExportState(state: boolean): void {
  isExporting = state
}

/**
 * 带状态管理的导出
 */
export async function exportWithState(
  messages: Message[],
  options: Partial<ExportOptions> = {}
): Promise<ExportResult> {
  if (isExporting) {
    throw new Error('Export already in progress')
  }

  try {
    setExportState(true)
    const result = exportMessages(messages, options)
    return result
  } finally {
    setExportState(false)
  }
}
