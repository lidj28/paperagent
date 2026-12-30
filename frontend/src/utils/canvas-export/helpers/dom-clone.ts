/**
 * Canvas Export Service - DOM Clone Helper
 * 离屏克隆工具，避免修改原始 DOM
 */

/**
 * 等待渲染稳定（双 RAF）
 *
 * @param win 目标窗口，默认为当前窗口
 * @returns Promise
 */
export function waitForRender(win: Window = window): Promise<void> {
  return new Promise((resolve) => {
    win.requestAnimationFrame(() => {
      win.requestAnimationFrame(() => resolve())
    })
  })
}

/**
 * 禁用元素内的动画
 *
 * @param doc 目标文档
 * @param attrName 标记属性名
 * @returns 注入的 style 元素
 */
export function disableAnimations(
  doc: Document,
  attrName: string = 'data-capture-temp'
): HTMLStyleElement {
  const style = doc.createElement('style')
  style.setAttribute(attrName, 'true')
  style.textContent = `
    *, *::before, *::after {
      animation: none !important;
      transition: none !important;
    }
  `
  doc.head.appendChild(style)
  return style
}

/**
 * 隐藏滚动条
 *
 * @param element 目标元素
 * @returns 恢复函数
 */
export function hideScrollbar(element: HTMLElement): () => void {
  const className = 'capture-hide-scrollbar'

  // 添加全局样式（如果不存在）
  if (!document.getElementById('capture-scrollbar-style')) {
    const style = document.createElement('style')
    style.id = 'capture-scrollbar-style'
    style.textContent = `
      .${className}::-webkit-scrollbar {
        display: none !important;
      }
      .${className} {
        -ms-overflow-style: none !important;
        scrollbar-width: none !important;
      }
    `
    document.head.appendChild(style)
  }

  element.classList.add(className)

  return () => {
    element.classList.remove(className)
  }
}

/**
 * 保存并修改元素样式
 *
 * @param element 目标元素
 * @param newStyles 新样式
 * @returns 恢复函数
 */
export function modifyStyles(
  element: HTMLElement,
  newStyles: Record<string, string>
): () => void {
  const originalStyles: Record<string, string> = {}

  // 保存原始样式并应用新样式
  for (const key of Object.keys(newStyles)) {
    originalStyles[key] = element.style.getPropertyValue(key) || (element.style as any)[key] || ''
    ;(element.style as any)[key] = newStyles[key]
  }

  // 返回恢复函数
  return () => {
    for (const key of Object.keys(originalStyles)) {
      ;(element.style as any)[key] = originalStyles[key]
    }
  }
}
