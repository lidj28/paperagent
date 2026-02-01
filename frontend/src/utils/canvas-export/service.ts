/**
 * Canvas Export Service - Core Service
 * 统一 Canvas 渲染/导出服务核心类
 */

import { DOMCaptureAdapter } from './adapters/dom'
import { ScrollableCaptureAdapter } from './adapters/scrollable'
import { IframeCaptureAdapter } from './adapters/iframe'
import { SVGCaptureAdapter } from './adapters/svg'
import {
  DEFAULT_TIMEOUT,
  DEFAULT_IMAGE_TYPE,
  DEFAULT_IMAGE_QUALITY
} from './constants'
import type {
  CaptureOptions,
  CaptureResult,
  CaptureTarget,
  CaptureAdapter,
  CaptureMeta,
  ExportFormat
} from './types'

/**
 * Canvas 导出服务（单例）
 */
export class CanvasExportService {
  private static instance: CanvasExportService
  private adapters: Map<string, CaptureAdapter>

  private constructor() {
    this.adapters = new Map<string, CaptureAdapter>()
    this.adapters.set('element', new DOMCaptureAdapter())
    this.adapters.set('scrollable', new ScrollableCaptureAdapter())
    this.adapters.set('iframe', new IframeCaptureAdapter())
    this.adapters.set('svg', new SVGCaptureAdapter())
  }

  /**
   * 获取服务实例
   */
  static getInstance(): CanvasExportService {
    if (!this.instance) {
      this.instance = new CanvasExportService()
    }
    return this.instance
  }

  /**
   * 统一导出入口
   */
  async capture(options: CaptureOptions): Promise<CaptureResult> {
    const startTime = performance.now()
    const warnings: string[] = []

    const adapter = this.adapters.get(options.target.type)
    if (!adapter) {
      return {
        success: false,
        error: new Error(`Unsupported target type: ${options.target.type}`),
        meta: this.createEmptyMeta()
      }
    }

    let prepared
    try {
      options.onProgress?.('preparing')
      prepared = await this.withTimeout(
        adapter.prepare(options.target, options),
        options.timeout ?? DEFAULT_TIMEOUT,
        'Prepare timeout'
      )
      warnings.push(...prepared.warnings)

      options.onProgress?.('rendering')
      const canvas = await this.withTimeout(
        adapter.render(prepared, options),
        options.timeout ?? DEFAULT_TIMEOUT,
        'Render timeout'
      )

      // 应用裁剪
      const finalCanvas = options.clip ? this.applyClip(canvas, options.clip) : canvas

      // 转换输出格式
      options.onProgress?.('converting')
      const data = await this.convertOutput(finalCanvas, options)

      options.onProgress?.('done')

      return {
        success: true,
        data,
        warnings: warnings.length > 0 ? warnings : undefined,
        meta: {
          originalWidth: prepared.originalSize.width,
          originalHeight: prepared.originalSize.height,
          renderedWidth: prepared.renderSize.width,
          renderedHeight: prepared.renderSize.height,
          scaleFactor: prepared.scaleFactor,
          duration: performance.now() - startTime
        }
      }
    } catch (error) {
      return {
        success: false,
        error: error as Error,
        warnings: warnings.length > 0 ? warnings : undefined,
        meta: this.createEmptyMeta()
      }
    } finally {
      if (prepared) {
        adapter.cleanup(prepared)
      }
    }
  }

  /**
   * 便捷方法：导出为 Blob
   */
  async captureAsBlob(
    target: CaptureTarget,
    opts?: Partial<Omit<CaptureOptions, 'target' | 'format'>>
  ): Promise<Blob | null> {
    const result = await this.capture({
      ...opts,
      target,
      format: 'blob'
    })
    return result.success ? (result.data as Blob) : null
  }

  /**
   * 便捷方法：导出为 Data URL
   */
  async captureAsDataURL(
    target: CaptureTarget,
    opts?: Partial<Omit<CaptureOptions, 'target' | 'format'>>
  ): Promise<string | null> {
    const result = await this.capture({
      ...opts,
      target,
      format: 'dataURL'
    })
    return result.success ? (result.data as string) : null
  }

  /**
   * 便捷方法：导出为 Canvas
   */
  async captureAsCanvas(
    target: CaptureTarget,
    opts?: Partial<Omit<CaptureOptions, 'target' | 'format'>>
  ): Promise<HTMLCanvasElement | null> {
    const result = await this.capture({
      ...opts,
      target,
      format: 'canvas'
    })
    return result.success ? (result.data as HTMLCanvasElement) : null
  }

  /**
   * 便捷方法：复制到剪贴板
   */
  async captureToClipboard(
    target: CaptureTarget,
    opts?: Partial<Omit<CaptureOptions, 'target' | 'format'>>
  ): Promise<boolean> {
    const blob = await this.captureAsBlob(target, opts)
    if (!blob) return false

    try {
      await navigator.clipboard.write([
        new ClipboardItem({ 'image/png': blob })
      ])
      return true
    } catch {
      return false
    }
  }

  /**
   * 便捷方法：下载为文件
   */
  async captureToFile(
    target: CaptureTarget,
    filename: string,
    opts?: Partial<Omit<CaptureOptions, 'target' | 'format'>>
  ): Promise<boolean> {
    const dataUrl = await this.captureAsDataURL(target, opts)
    if (!dataUrl) return false

    try {
      const link = document.createElement('a')
      link.download = filename
      link.href = dataUrl
      link.click()
      return true
    } catch {
      return false
    }
  }

  /**
   * 带超时的 Promise 包装
   */
  private withTimeout<T>(
    promise: Promise<T>,
    timeout: number,
    message: string
  ): Promise<T> {
    return Promise.race([
      promise,
      new Promise<T>((_, reject) =>
        setTimeout(() => reject(new Error(message)), timeout)
      )
    ])
  }

  /**
   * 应用裁剪
   */
  private applyClip(
    canvas: HTMLCanvasElement,
    clip: { x: number; y: number; width: number; height: number }
  ): HTMLCanvasElement {
    const clipped = document.createElement('canvas')
    clipped.width = clip.width
    clipped.height = clip.height

    const ctx = clipped.getContext('2d')
    if (!ctx) return canvas

    ctx.drawImage(
      canvas,
      clip.x,
      clip.y,
      clip.width,
      clip.height,
      0,
      0,
      clip.width,
      clip.height
    )

    return clipped
  }

  /**
   * 转换输出格式
   */
  private async convertOutput(
    canvas: HTMLCanvasElement,
    options: CaptureOptions
  ): Promise<HTMLCanvasElement | Blob | string> {
    const format: ExportFormat = options.format ?? 'canvas'
    const imageType = options.imageType ?? DEFAULT_IMAGE_TYPE
    const quality = options.quality ?? DEFAULT_IMAGE_QUALITY

    switch (format) {
      case 'canvas':
        return canvas

      case 'dataURL':
        return canvas.toDataURL(imageType, quality)

      case 'blob':
        return new Promise((resolve, reject) => {
          canvas.toBlob(
            (blob) => {
              if (blob) {
                resolve(blob)
              } else {
                reject(new Error('Failed to create blob'))
              }
            },
            imageType,
            quality
          )
        })

      default:
        return canvas
    }
  }

  /**
   * 创建空的元信息
   */
  private createEmptyMeta(): CaptureMeta {
    return {
      originalWidth: 0,
      originalHeight: 0,
      renderedWidth: 0,
      renderedHeight: 0,
      scaleFactor: 0,
      duration: 0
    }
  }
}

/**
 * 导出服务单例
 */
export const canvasExport = CanvasExportService.getInstance()
