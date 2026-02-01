/**
 * Canvas Export Service - Dimension Helper
 * 尺寸计算与降级处理
 */

import { MAX_CANVAS_DIMENSION, SAFE_CANVAS_AREA } from '../constants'
import type { DimensionResult } from '../types'

/**
 * 计算安全的渲染尺寸
 * 基于 DPR 和最大像素限制进行降级
 *
 * @param originalWidth 原始宽度
 * @param originalHeight 原始高度
 * @param pixelRatio 像素比例
 * @param maxDimension 最大尺寸限制
 * @returns 计算后的尺寸和缩放因子
 */
export function calculateSafeDimensions(
  originalWidth: number,
  originalHeight: number,
  pixelRatio: number,
  maxDimension: number = MAX_CANVAS_DIMENSION
): DimensionResult {
  const warnings: string[] = []

  // 计算目标像素尺寸
  let targetWidth = originalWidth * pixelRatio
  let targetHeight = originalHeight * pixelRatio
  let scaleFactor = pixelRatio

  // 检查单边上限
  const maxSide = Math.max(targetWidth, targetHeight)
  if (maxSide > maxDimension) {
    const downscale = maxDimension / maxSide
    scaleFactor *= downscale
    targetWidth *= downscale
    targetHeight *= downscale
    warnings.push(
      `尺寸超过 ${maxDimension}px 上限，已降级至 ${scaleFactor.toFixed(2)}x`
    )
  }

  // 检查总像素数（避免内存溢出）
  const totalPixels = targetWidth * targetHeight
  if (totalPixels > SAFE_CANVAS_AREA) {
    const areaScale = Math.sqrt(SAFE_CANVAS_AREA / totalPixels)
    scaleFactor *= areaScale
    targetWidth *= areaScale
    targetHeight *= areaScale
    warnings.push(
      `总像素数过大，已进一步降级至 ${scaleFactor.toFixed(2)}x`
    )
  }

  return {
    width: Math.floor(targetWidth),
    height: Math.floor(targetHeight),
    scaleFactor,
    warnings
  }
}

/**
 * 获取元素的完整滚动尺寸
 *
 * @param element 目标元素
 * @returns 宽度和高度
 */
export function getScrollSize(element: HTMLElement): { width: number; height: number } {
  return {
    width: Math.max(element.scrollWidth, element.clientWidth, element.offsetWidth),
    height: Math.max(element.scrollHeight, element.clientHeight, element.offsetHeight)
  }
}

/**
 * 获取 iframe 文档的完整尺寸
 *
 * @param doc iframe 文档
 * @returns 宽度和高度
 */
export function getIframeDocumentSize(doc: Document): { width: number; height: number } {
  const { documentElement: de, body } = doc
  return {
    width: Math.max(
      body?.scrollWidth ?? 0,
      de?.scrollWidth ?? 0,
      body?.clientWidth ?? 0,
      de?.clientWidth ?? 0
    ),
    height: Math.max(
      body?.scrollHeight ?? 0,
      de?.scrollHeight ?? 0,
      body?.clientHeight ?? 0,
      de?.clientHeight ?? 0
    )
  }
}

/**
 * 检查尺寸是否超过限制
 *
 * @param width 宽度
 * @param height 高度
 * @param maxDimension 最大尺寸
 * @returns 是否超过限制
 */
export function isDimensionExceeded(
  width: number,
  height: number,
  maxDimension: number = MAX_CANVAS_DIMENSION
): boolean {
  return width > maxDimension || height > maxDimension
}
