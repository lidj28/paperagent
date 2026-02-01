/**
 * Canvas Export Service - Scrollable Adapter
 * 可滚动容器截图适配器
 */

import * as htmlToImage from 'html-to-image'
import { calculateSafeDimensions, getScrollSize } from '../helpers/dimension'
import { hideScrollbar, modifyStyles, waitForRender } from '../helpers/dom-clone'
import type {
  CaptureAdapter,
  CaptureTarget,
  CaptureOptions,
  PrepareResult
} from '../types'

export class ScrollableCaptureAdapter implements CaptureAdapter {
  readonly type = 'scrollable' as const

  async prepare(target: CaptureTarget, options: CaptureOptions): Promise<PrepareResult> {
    if (target.type !== 'scrollable') {
      throw new Error('Invalid target type for ScrollableCaptureAdapter')
    }

    const element = target.element
    const warnings: string[] = []
    const cleanupTasks: Array<() => void> = []

    // 保存原始滚动位置
    const originalScrollTop = element.scrollTop
    const originalScrollLeft = element.scrollLeft

    // 隐藏滚动条
    const restoreScrollbar = hideScrollbar(element)
    cleanupTasks.push(restoreScrollbar)

    // 修改样式以显示完整内容
    const restoreStyles = modifyStyles(element, {
      height: 'auto',
      maxHeight: 'none',
      overflow: 'visible',
      position: 'static'
    })
    cleanupTasks.push(restoreStyles)

    // 等待渲染稳定
    await waitForRender()

    // 获取完整尺寸
    const { width, height } = getScrollSize(element)

    // 计算安全尺寸
    const pixelRatio = options.pixelRatio ?? window.devicePixelRatio ?? 1
    const dims = calculateSafeDimensions(width, height, pixelRatio, options.maxDimension)
    warnings.push(...dims.warnings)

    // 恢复滚动位置的清理任务
    cleanupTasks.push(() => {
      setTimeout(() => {
        element.scrollTop = originalScrollTop
        element.scrollLeft = originalScrollLeft
      }, 0)
    })

    return {
      renderTarget: element,
      originalSize: { width, height },
      renderSize: { width: dims.width, height: dims.height },
      scaleFactor: dims.scaleFactor,
      cleanupTasks,
      warnings,
      context: {
        originalScrollTop,
        originalScrollLeft
      }
    }
  }

  async render(prepared: PrepareResult, options: CaptureOptions): Promise<HTMLCanvasElement> {
    const element = prepared.renderTarget as HTMLElement
    const computedStyle = window.getComputedStyle(element)

    const backgroundColor =
      options.backgroundColor ??
      (computedStyle.getPropertyValue('--color-background') || computedStyle.backgroundColor) ??
      '#ffffff'

    return htmlToImage.toCanvas(element, {
      backgroundColor,
      cacheBust: true,
      pixelRatio: prepared.scaleFactor,
      skipAutoScale: true,
      canvasWidth: prepared.renderSize.width,
      canvasHeight: prepared.renderSize.height,
      style: {
        backgroundColor,
        color: computedStyle.color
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
