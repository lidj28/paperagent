/**
 * Canvas Export Service - Font Inline Helper
 * 字体内联处理，解决跨域字体问题
 */

import {
  FONT_EXT_REGEX,
  FONT_URL_REGEX,
  FONT_FACE_REGEX
} from '../constants'

/**
 * 将 URL 资源转换为 Data URL
 *
 * @param url 资源 URL
 * @returns Data URL 或原始 URL（失败时）
 */
async function fetchAsDataUrl(url: string): Promise<string> {
  try {
    const res = await fetch(url, { mode: 'cors', credentials: 'omit' })
    if (!res.ok) return url

    const blob = await res.blob()
    return new Promise((resolve) => {
      const reader = new FileReader()
      reader.onloadend = () => resolve(reader.result as string)
      reader.onerror = () => resolve(url)
      reader.readAsDataURL(blob)
    })
  } catch {
    return url
  }
}

/**
 * 处理 CSS 文本中的字体 URL，转换为 Data URL
 *
 * @param cssText CSS 文本
 * @param baseUrl 基础 URL（用于解析相对路径）
 * @returns 处理后的 @font-face 规则数组
 */
async function processCss(cssText: string, baseUrl: string): Promise<string[]> {
  const fontBlocks: string[] = []
  const regex = new RegExp(FONT_FACE_REGEX.source, 'g')
  let match: RegExpExecArray | null

  while ((match = regex.exec(cssText)) !== null) {
    let block = match[0]
    const fontUrls: Array<[string, string]> = []

    // 提取所有字体 URL
    const urlRegex = new RegExp(FONT_URL_REGEX.source, 'g')
    let urlMatch: RegExpExecArray | null

    while ((urlMatch = urlRegex.exec(block)) !== null) {
      const url = urlMatch[2]
      if (!url.startsWith('data:') && FONT_EXT_REGEX.test(url)) {
        try {
          const absoluteUrl = new URL(url, baseUrl).href
          fontUrls.push([urlMatch[0], absoluteUrl])
        } catch {
          // 忽略无效 URL
        }
      }
    }

    // 并行处理所有字体 URL
    const dataUrls = await Promise.all(
      fontUrls.map(async ([original, url]) => {
        const dataUrl = await fetchAsDataUrl(url)
        return [original, `url(${dataUrl})`] as const
      })
    )

    // 替换 URL
    dataUrls.forEach(([original, replacement]) => {
      block = block.replace(original, replacement)
    })

    fontBlocks.push(block)
  }

  return fontBlocks
}

/**
 * 从文档中提取并内联所有字体
 *
 * @param doc 目标文档
 * @returns 内联后的字体 CSS
 */
export async function inlineFonts(doc: Document): Promise<string> {
  const allFontBlocks: string[] = []

  // 处理外部样式表
  const externalSheets = doc.querySelectorAll<HTMLLinkElement>('link[rel="stylesheet"]')
  await Promise.all(
    Array.from(externalSheets).map(async (link) => {
      if (!link.href) return
      try {
        const res = await fetch(link.href, { mode: 'cors', credentials: 'omit' })
        if (res.ok) {
          const cssText = await res.text()
          const blocks = await processCss(cssText, link.href)
          allFontBlocks.push(...blocks)
        }
      } catch {
        // 跨域失败，静默忽略
      }
    })
  )

  // 处理内联样式
  const inlineStyles = doc.querySelectorAll('style')
  await Promise.all(
    Array.from(inlineStyles).map(async (style) => {
      const cssText = style.textContent || ''
      const blocks = await processCss(cssText, doc.baseURI)
      allFontBlocks.push(...blocks)
    })
  )

  return allFontBlocks.join('\n')
}

/**
 * 将字体 CSS 注入到文档中
 *
 * @param doc 目标文档
 * @param fontCSS 字体 CSS
 * @param attrName 标记属性名
 * @returns 注入的 style 元素
 */
export function injectFontStyle(
  doc: Document,
  fontCSS: string,
  attrName: string = 'data-capture-fonts'
): HTMLStyleElement | null {
  if (!fontCSS.trim()) return null

  // 检查是否已存在
  const existing = doc.head.querySelector(`style[${attrName}="true"]`) as HTMLStyleElement | null
  if (existing) {
    existing.textContent = `${existing.textContent || ''}\n${fontCSS}`
    return existing
  }

  // 创建新的 style 元素
  const style = doc.createElement('style')
  style.setAttribute(attrName, 'true')
  style.textContent = fontCSS
  doc.head.appendChild(style)

  return style
}
