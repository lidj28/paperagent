/**
 * Canvas Export Service - Type Definitions
 * 统一 Canvas 渲染/导出服务类型定义
 */

/** 导出目标类型 */
export type CaptureTarget =
  | { type: 'element'; element: HTMLElement }
  | { type: 'scrollable'; element: HTMLElement }
  | { type: 'iframe'; iframe: HTMLIFrameElement }
  | { type: 'svg'; svg: SVGElement }

/** 导出格式 */
export type ExportFormat = 'canvas' | 'blob' | 'dataURL'

/** 图片类型 */
export type ImageType = 'image/png' | 'image/jpeg' | 'image/webp'

/** 裁剪区域 */
export interface ClipRect {
  x: number
  y: number
  width: number
  height: number
}

/** 导出配置 */
export interface CaptureOptions {
  /** 目标元素 */
  target: CaptureTarget

  /** 像素比例，默认 window.devicePixelRatio */
  pixelRatio?: number

  /** 背景色，默认透明或继承 */
  backgroundColor?: string

  /** 最大尺寸限制，默认 32767 */
  maxDimension?: number

  /** 超时时间（毫秒），默认 30000 */
  timeout?: number

  /** 裁剪区域 */
  clip?: ClipRect

  /** 输出格式，默认 'canvas' */
  format?: ExportFormat

  /** 图片类型，默认 'image/png' */
  imageType?: ImageType

  /** JPEG/WebP 质量 0-1 */
  quality?: number

  /** SVG preserveAspectRatio 属性 */
  preserveAspectRatio?: string

  /** 进度回调 */
  onProgress?: (stage: CaptureStage) => void
}

/** 捕获阶段 */
export type CaptureStage = 'preparing' | 'rendering' | 'converting' | 'done'

/** 尺寸信息 */
export interface SizeInfo {
  width: number
  height: number
}

/** 导出结果元信息 */
export interface CaptureMeta {
  /** 原始宽度 */
  originalWidth: number
  /** 原始高度 */
  originalHeight: number
  /** 渲染宽度 */
  renderedWidth: number
  /** 渲染高度 */
  renderedHeight: number
  /** 缩放因子 */
  scaleFactor: number
  /** 耗时（毫秒） */
  duration: number
}

/** 导出结果 */
export interface CaptureResult {
  /** 是否成功 */
  success: boolean
  /** 导出数据 */
  data?: HTMLCanvasElement | Blob | string
  /** 错误信息 */
  error?: Error
  /** 警告信息 */
  warnings?: string[]
  /** 元信息 */
  meta: CaptureMeta
}

/** 准备阶段结果 */
export interface PrepareResult {
  /** 用于渲染的元素（可能是克隆） */
  renderTarget: HTMLElement | SVGElement
  /** 原始尺寸 */
  originalSize: SizeInfo
  /** 计算后的渲染尺寸 */
  renderSize: SizeInfo
  /** 缩放因子 */
  scaleFactor: number
  /** 需要清理的资源 */
  cleanupTasks: Array<() => void>
  /** 警告信息 */
  warnings: string[]
  /** 额外上下文（适配器特定） */
  context?: Record<string, unknown>
}

/** 适配器接口 */
export interface CaptureAdapter {
  /** 适配器类型 */
  readonly type: CaptureTarget['type']

  /**
   * 准备阶段：克隆/稳定 DOM，不修改原始元素
   */
  prepare(target: CaptureTarget, options: CaptureOptions): Promise<PrepareResult>

  /**
   * 渲染阶段：生成 Canvas
   */
  render(prepared: PrepareResult, options: CaptureOptions): Promise<HTMLCanvasElement>

  /**
   * 清理阶段：移除临时元素/样式
   */
  cleanup(prepared: PrepareResult): void
}

/** 尺寸计算结果 */
export interface DimensionResult {
  width: number
  height: number
  scaleFactor: number
  warnings: string[]
}
