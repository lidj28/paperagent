/**
 * Canvas Export Service - Constants
 * 统一 Canvas 渲染/导出服务常量定义
 */

/** Canvas 单边最大像素尺寸 */
export const MAX_CANVAS_DIMENSION = 32767

/** Canvas 安全总像素数 (16384 * 16384) */
export const SAFE_CANVAS_AREA = 268435456

/** 默认超时时间（毫秒） */
export const DEFAULT_TIMEOUT = 30000

/** 字体加载超时时间（毫秒） */
export const FONT_LOAD_TIMEOUT = 2000

/** 默认图片类型 */
export const DEFAULT_IMAGE_TYPE = 'image/png' as const

/** 默认图片质量 */
export const DEFAULT_IMAGE_QUALITY = 0.92

/** 默认 SVG preserveAspectRatio */
export const DEFAULT_PRESERVE_ASPECT_RATIO = 'xMidYMid meet'

/** 字体文件扩展名正则 */
export const FONT_EXT_REGEX = /\.(woff2?|ttf|otf|eot)(\?|#|$)/i

/** 字体 URL 正则 */
export const FONT_URL_REGEX = /url\((['"]?)([^)"']+)\1\)/g

/** @font-face 规则正则 */
export const FONT_FACE_REGEX = /@font-face\s*\{[^}]+\}/g

/** 临时样式标记属性 */
export const TEMP_STYLE_ATTR = 'data-capture-temp'

/** 内联字体样式标记属性 */
export const INLINE_FONTS_ATTR = 'data-capture-fonts'
