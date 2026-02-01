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
 * 创建离屏克隆配置
 */
export interface CloneOptions {
  /** 是否内联计算样式 */
  inlineStyles?: boolean
  /** 是否处理图片 */
  processImages?: boolean
  /** 自定义宽度 */
  width?: number
  /** 自定义高度 */
  height?: number
}

/**
 * 离屏克隆结果
 */
export interface CloneResult {
  /** 克隆的元素 */
  clone: HTMLElement
  /** 离屏容器 */
  container: HTMLDivElement
  /** 清理函数 */
  cleanup: () => void
}

/**
 * 创建离屏克隆，不影响原始 DOM
 *
 * @param element 原始元素
 * @param options 克隆配置
 * @returns 克隆结果
 */
export async function createOffscreenClone(
  element: HTMLElement,
  options: CloneOptions = {}
): Promise<CloneResult> {
  const {
    width = element.scrollWidth,
    height = element.scrollHeight
  } = options

  // 1. 深度克隆
  const clone = element.cloneNode(true) as HTMLElement

  // 2. 创建离屏容器
  const container = document.createElement('div')
  container.style.cssText = `
    position: fixed;
    left: -99999px;
    top: 0;
    width: ${width}px;
    height: ${height}px;
    overflow: visible;
    pointer-events: none;
    z-index: -1;
    visibility: hidden;
  `

  // 3. 复制计算样式到克隆元素
  const computedStyle = window.getComputedStyle(element)
  clone.style.width = `${width}px`
  clone.style.height = `${height}px`
  clone.style.overflow = 'visible'
  clone.style.position = 'static'
  clone.style.transform = 'none'
  clone.style.backgroundColor = computedStyle.backgroundColor

  // 4. 处理懒加载图片
  clone.querySelectorAll('img[loading="lazy"]').forEach((img) => {
    img.setAttribute('loading', 'eager')
  })

  // 5. 挂载到 DOM
  container.appendChild(clone)
  document.body.appendChild(container)

  // 6. 等待渲染稳定
  await waitForRender()

  return {
    clone,
    container,
    cleanup: () => {
      container.remove()
    }
  }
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
