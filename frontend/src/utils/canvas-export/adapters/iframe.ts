/**
 * Canvas Export Service - iframe Adapter
 * iframe 内容截图适配器
 */

import * as htmlToImage from 'html-to-image'
import { calculateSafeDimensions, getIframeDocumentSize } from '../helpers/dimension'
import { disableAnimations, waitForRender } from '../helpers/dom-clone'
import { inlineFonts, injectFontStyle } from '../helpers/font-inline'
import { FONT_LOAD_TIMEOUT, TEMP_STYLE_ATTR, INLINE_FONTS_ATTR } from '../constants'
import type {
  CaptureAdapter,
  CaptureTarget,
  CaptureOptions,
  PrepareResult
} from '../types'

export class IframeCaptureAdapter implements CaptureAdapter {
  readonly type = 'iframe' as const

  async prepare(target: CaptureTarget, options: CaptureOptions): Promise<PrepareResult> {
    if (target.type !== 'iframe') {
      throw new Error('Invalid target type for IframeCaptureAdapter')
    }

    const iframe = target.iframe
    const doc = iframe.contentDocument
    const win = iframe.contentWindow

    if (!doc || !win) {
      throw new Error('Cannot access iframe content (cross-origin?)')
    }

    const warnings: string[] = []
    const cleanupTasks: Array<() => void> = []

    // 1. 禁用动画
    const animStyle = disableAnimations(doc, TEMP_STYLE_ATTR)
    cleanupTasks.push(() => animStyle.remove())

    // 2. 强制加载懒加载图片
    doc.querySelectorAll('img[loading="lazy"]').forEach((img) => {
      img.setAttribute('loading', 'eager')
    })

    // 3. 内联字体
    try {
      const fontCSS = await inlineFonts(doc)
      if (fontCSS.trim()) {
        const fontStyle = injectFontStyle(doc, fontCSS, INLINE_FONTS_ATTR)
        if (fontStyle) {
          cleanupTasks.push(() => fontStyle.remove())
        }
      }
    } catch (err) {
      warnings.push('字体内联失败，可能影响渲染效果')
    }

    // 4. 等待字体加载
    await Promise.race([
      (doc as any).fonts?.ready ?? Promise.resolve(),
      new Promise((r) => setTimeout(r, FONT_LOAD_TIMEOUT))
    ])

    // 5. 等待渲染稳定（双 RAF）
    await waitForRender(win)

    // 6. 计算尺寸
    const { width, height } = getIframeDocumentSize(doc)

    // 7. 计算安全尺寸
    const pixelRatio = options.pixelRatio ?? win.devicePixelRatio ?? 1
    const dims = calculateSafeDimensions(width, height, pixelRatio, options.maxDimension)
    warnings.push(...dims.warnings)

    return {
      renderTarget: doc.documentElement,
      originalSize: { width, height },
      renderSize: { width: dims.width, height: dims.height },
      scaleFactor: dims.scaleFactor,
      cleanupTasks,
      warnings,
      context: {
        document: doc,
        window: win
      }
    }
  }

  async render(prepared: PrepareResult, options: CaptureOptions): Promise<HTMLCanvasElement> {
    const de = prepared.renderTarget as HTMLElement
    const doc = de.ownerDocument!
    const win = doc.defaultView!
    const body = doc.body

    const computedStyle = win.getComputedStyle(body)
    const backgroundColor =
      options.backgroundColor ??
      computedStyle.backgroundColor ??
      '#ffffff'
    const color = computedStyle.color ?? '#000000'

    return htmlToImage.toCanvas(de, {
      backgroundColor,
      cacheBust: true,
      pixelRatio: prepared.scaleFactor,
      skipAutoScale: true,
      width: prepared.originalSize.width,
      height: prepared.originalSize.height,
      style: {
        backgroundColor,
        color,
        width: `${prepared.originalSize.width}px`,
        height: `${prepared.originalSize.height}px`,
        overflow: 'visible',
        display: 'block'
      }
    })
  }

  cleanup(prepared: PrepareResult): void {
    // 按逆序执行清理任务
    const tasks = [...prepared.cleanupTasks].reverse()
    tasks.forEach((task) => {
      try {
        task()
      } catch {
        // 忽略清理错误
      }
    })
  }
}
