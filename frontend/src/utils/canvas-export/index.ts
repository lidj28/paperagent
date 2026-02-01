/**
 * Canvas Export Service
 * 统一 Canvas 渲染/导出服务
 *
 * @example
 * ```typescript
 * import { canvasExport } from '@/utils/canvas-export'
 *
 * // 方式1: 完整配置
 * const result = await canvasExport.capture({
 *   target: { type: 'iframe', iframe: iframeRef.value },
 *   pixelRatio: 2,
 *   backgroundColor: '#ffffff'
 * })
 *
 * // 方式2: 便捷方法
 * const blob = await canvasExport.captureAsBlob({ type: 'element', element: el })
 * const dataUrl = await canvasExport.captureAsDataURL({ type: 'scrollable', element: el })
 * await canvasExport.captureToClipboard({ type: 'iframe', iframe: iframe })
 * await canvasExport.captureToFile({ type: 'svg', svg: svgEl }, 'chart.png')
 * ```
 */

// 导出服务
export { CanvasExportService, canvasExport } from './service'

// 导出类型
export type {
  CaptureTarget,
  CaptureOptions,
  CaptureResult,
  CaptureStage,
  CaptureMeta,
  ExportFormat,
  ImageType,
  ClipRect,
  SizeInfo,
  DimensionResult,
  PrepareResult,
  CaptureAdapter
} from './types'

// 导出常量
export {
  MAX_CANVAS_DIMENSION,
  SAFE_CANVAS_AREA,
  DEFAULT_TIMEOUT,
  FONT_LOAD_TIMEOUT,
  DEFAULT_IMAGE_TYPE,
  DEFAULT_IMAGE_QUALITY,
  DEFAULT_PRESERVE_ASPECT_RATIO
} from './constants'

// 导出适配器（供扩展使用）
export { DOMCaptureAdapter } from './adapters/dom'
export { ScrollableCaptureAdapter } from './adapters/scrollable'
export { IframeCaptureAdapter } from './adapters/iframe'
export { SVGCaptureAdapter } from './adapters/svg'

// 导出辅助函数
export {
  calculateSafeDimensions,
  getScrollSize,
  getIframeDocumentSize,
  isDimensionExceeded
} from './helpers/dimension'

export {
  waitForRender,
  createOffscreenClone,
  disableAnimations,
  hideScrollbar,
  modifyStyles
} from './helpers/dom-clone'

export {
  inlineFonts,
  injectFontStyle
} from './helpers/font-inline'
