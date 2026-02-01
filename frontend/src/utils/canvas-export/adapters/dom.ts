/**
 * Canvas Export Service - DOM Adapter
 * 普通 DOM 元素截图适配器
 */

import * as htmlToImage from 'html-to-image'
import { calculateSafeDimensions, getScrollSize } from '../helpers/dimension'
import type {
  CaptureAdapter,
  CaptureTarget,
  CaptureOptions,
  PrepareResult
} from '../types'

export class DOMCaptureAdapter implements CaptureAdapter {
  readonly type = 'element' as const

  async prepare(target: CaptureTarget, options: CaptureOptions): Promise<PrepareResult> {
    if (target.type !== 'element') {
      throw new Error('Invalid target type for DOMCaptureAdapter')
    }

    const element = target.element
    const warnings: string[] = []
    const cleanupTasks: Array<() => void> = []

    // 获取元素尺寸
    const { width, height } = getScrollSize(element)

    // 计算安全尺寸
    const pixelRatio = options.pixelRatio ?? window.devicePixelRatio ?? 1
    const dims = calculateSafeDimensions(width, height, pixelRatio, options.maxDimension)
    warnings.push(...dims.warnings)

    return {
      renderTarget: element,
      originalSize: { width, height },
      renderSize: { width: dims.width, height: dims.height },
      scaleFactor: dims.scaleFactor,
      cleanupTasks,
      warnings
    }
  }

  async render(prepared: PrepareResult, options: CaptureOptions): Promise<HTMLCanvasElement> {
    const element = prepared.renderTarget as HTMLElement
    const computedStyle = window.getComputedStyle(element)

    const backgroundColor =
      options.backgroundColor ??
      computedStyle.backgroundColor ??
      '#ffffff'

    return htmlToImage.toCanvas(element, {
      backgroundColor,
      cacheBust: true,
      pixelRatio: prepared.scaleFactor,
      skipAutoScale: true,
      width: prepared.originalSize.width,
      height: prepared.originalSize.height,
      style: {
        backgroundColor,
        color: computedStyle.color
      }
    })
  }

  cleanup(prepared: PrepareResult): void {
    prepared.cleanupTasks.forEach((task) => {
      try {
        task()
      } catch {
        // 忽略清理错误
      }
    })
  }
}
