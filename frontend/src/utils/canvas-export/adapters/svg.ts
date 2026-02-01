/**
 * Canvas Export Service - SVG Adapter
 * SVG 元素截图适配器
 */

import { calculateSafeDimensions } from '../helpers/dimension'
import { DEFAULT_PRESERVE_ASPECT_RATIO } from '../constants'
import type {
  CaptureAdapter,
  CaptureTarget,
  CaptureOptions,
  PrepareResult
} from '../types'

export class SVGCaptureAdapter implements CaptureAdapter {
  readonly type = 'svg' as const

  async prepare(target: CaptureTarget, options: CaptureOptions): Promise<PrepareResult> {
    if (target.type !== 'svg') {
      throw new Error('Invalid target type for SVGCaptureAdapter')
    }

    const svg = target.svg
    const warnings: string[] = []

    // 获取 SVG 尺寸
    const viewBox = svg.getAttribute('viewBox')?.split(/\s+/).map(Number) || []
    const rect = svg.getBoundingClientRect()

    let width = viewBox[2] || parseFloat(svg.getAttribute('width') || '') || rect.width
    let height = viewBox[3] || parseFloat(svg.getAttribute('height') || '') || rect.height

    // 如果无法获取尺寸，尝试测量
    if (!width || !height) {
      const measured = this.measureSVG(svg)
      width = measured.width || 300
      height = measured.height || 150
      warnings.push('SVG 尺寸无法确定，使用测量值或默认值')
    }

    // 计算安全尺寸
    const pixelRatio = options.pixelRatio ?? window.devicePixelRatio ?? 1
    const dims = calculateSafeDimensions(width, height, pixelRatio, options.maxDimension)
    warnings.push(...dims.warnings)

    return {
      renderTarget: svg,
      originalSize: { width, height },
      renderSize: { width: dims.width, height: dims.height },
      scaleFactor: dims.scaleFactor,
      cleanupTasks: [],
      warnings
    }
  }

  async render(prepared: PrepareResult, options: CaptureOptions): Promise<HTMLCanvasElement> {
    const svg = prepared.renderTarget as SVGElement
    const { width, height } = prepared.originalSize
    const scale = prepared.scaleFactor

    // 克隆 SVG 以避免修改原始元素
    const clone = svg.cloneNode(true) as SVGElement

    // 确保有 viewBox
    if (!clone.hasAttribute('viewBox')) {
      clone.setAttribute('viewBox', `0 0 ${width} ${height}`)
    }

    // 保留或设置 preserveAspectRatio（可配置）
    const par =
      options.preserveAspectRatio ??
      clone.getAttribute('preserveAspectRatio') ??
      DEFAULT_PRESERVE_ASPECT_RATIO
    clone.setAttribute('preserveAspectRatio', par)

    // 设置导出尺寸
    clone.setAttribute('width', String(width))
    clone.setAttribute('height', String(height))

    // 序列化为 Data URL
    const svgData = new XMLSerializer().serializeToString(clone)
    const svgBase64 = this.svgToBase64(svgData)

    // 创建 Canvas
    const canvas = document.createElement('canvas')
    canvas.width = prepared.renderSize.width
    canvas.height = prepared.renderSize.height

    const ctx = canvas.getContext('2d')
    if (!ctx) {
      throw new Error('Failed to get canvas context')
    }

    // 绘制背景
    if (options.backgroundColor) {
      ctx.fillStyle = options.backgroundColor
      ctx.fillRect(0, 0, canvas.width, canvas.height)
    }

    // 加载并绘制 SVG
    return new Promise((resolve, reject) => {
      const img = new Image()
      img.crossOrigin = 'anonymous'

      img.onload = () => {
        ctx.scale(scale, scale)
        ctx.drawImage(img, 0, 0, width, height)
        resolve(canvas)
      }

      img.onerror = () => reject(new Error('Failed to load SVG as image'))
      img.src = svgBase64
    })
  }

  cleanup(): void {
    // SVG 适配器无需清理
  }

  /**
   * 测量 SVG 元素尺寸
   */
  private measureSVG(svg: SVGElement): { width: number; height: number } {
    const clone = svg.cloneNode(true) as SVGElement
    clone.style.cssText = 'position:absolute;left:-9999px;visibility:hidden;'
    clone.removeAttribute('width')
    clone.removeAttribute('height')

    const container = document.createElement('div')
    container.style.cssText = 'position:absolute;left:-9999px;visibility:hidden;'
    container.appendChild(clone)
    document.body.appendChild(container)

    const rect = clone.getBoundingClientRect()
    container.remove()

    return { width: rect.width, height: rect.height }
  }

  /**
   * 将 SVG 数据转换为 Base64 Data URL
   */
  private svgToBase64(svgData: string): string {
    try {
      // 使用 TextEncoder 处理 Unicode 字符
      const encoder = new TextEncoder()
      const encoded = encoder.encode(svgData)
      const binary = Array.from(encoded, (byte) => String.fromCodePoint(byte)).join('')
      return `data:image/svg+xml;base64,${btoa(binary)}`
    } catch {
      // 回退方案
      return `data:image/svg+xml;base64,${btoa(unescape(encodeURIComponent(svgData)))}`
    }
  }
}
