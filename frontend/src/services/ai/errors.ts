/**
 * AI Service Error Handling
 *
 * Unified error mapping and handling for AI provider responses.
 * Based on Cherry-Studio's error handling patterns.
 */

// ==================== Error Types ====================

export enum AiErrorCode {
  // Authentication errors
  UNAUTHORIZED = 'UNAUTHORIZED',           // 401
  FORBIDDEN = 'FORBIDDEN',                 // 403
  API_KEY_INVALID = 'API_KEY_INVALID',     // Invalid API key
  API_KEY_MISSING = 'API_KEY_MISSING',     // No API key configured

  // Rate limiting
  RATE_LIMITED = 'RATE_LIMITED',           // 429
  QUOTA_EXCEEDED = 'QUOTA_EXCEEDED',       // Usage quota exceeded
  INSUFFICIENT_BALANCE = 'INSUFFICIENT_BALANCE', // Account balance depleted

  // Server errors
  SERVER_ERROR = 'SERVER_ERROR',           // 5xx
  SERVICE_UNAVAILABLE = 'SERVICE_UNAVAILABLE', // 503
  BAD_GATEWAY = 'BAD_GATEWAY',             // 502

  // Network errors
  NETWORK_ERROR = 'NETWORK_ERROR',         // Connection failed
  TIMEOUT = 'TIMEOUT',                     // Request timeout
  ABORTED = 'ABORTED',                     // Request aborted by user

  // Request errors
  BAD_REQUEST = 'BAD_REQUEST',             // 400
  NOT_FOUND = 'NOT_FOUND',                 // 404
  CONTENT_FILTERED = 'CONTENT_FILTERED',   // Content policy violation
  CONTEXT_LENGTH_EXCEEDED = 'CONTEXT_LENGTH_EXCEEDED', // Token limit

  // Provider-specific
  MODEL_NOT_FOUND = 'MODEL_NOT_FOUND',     // Model doesn't exist
  MODEL_OVERLOADED = 'MODEL_OVERLOADED',   // Model capacity exceeded

  // Generic
  UNKNOWN = 'UNKNOWN',                     // Unknown error
}

export interface AiError {
  code: AiErrorCode
  message: string
  status?: number
  providerId?: string
  modelId?: string
  retryable: boolean
  retryAfter?: number // seconds
  i18nKey?: string
  originalError?: unknown
}

// ==================== Error Messages (i18n keys) ====================

export const ERROR_I18N_KEYS: Record<AiErrorCode, string> = {
  [AiErrorCode.UNAUTHORIZED]: 'error.ai.unauthorized',
  [AiErrorCode.FORBIDDEN]: 'error.ai.forbidden',
  [AiErrorCode.API_KEY_INVALID]: 'error.ai.api_key_invalid',
  [AiErrorCode.API_KEY_MISSING]: 'error.ai.api_key_missing',
  [AiErrorCode.RATE_LIMITED]: 'error.ai.rate_limited',
  [AiErrorCode.QUOTA_EXCEEDED]: 'error.ai.quota_exceeded',
  [AiErrorCode.INSUFFICIENT_BALANCE]: 'error.ai.insufficient_balance',
  [AiErrorCode.SERVER_ERROR]: 'error.ai.server_error',
  [AiErrorCode.SERVICE_UNAVAILABLE]: 'error.ai.service_unavailable',
  [AiErrorCode.BAD_GATEWAY]: 'error.ai.bad_gateway',
  [AiErrorCode.NETWORK_ERROR]: 'error.ai.network_error',
  [AiErrorCode.TIMEOUT]: 'error.ai.timeout',
  [AiErrorCode.ABORTED]: 'error.ai.aborted',
  [AiErrorCode.BAD_REQUEST]: 'error.ai.bad_request',
  [AiErrorCode.NOT_FOUND]: 'error.ai.not_found',
  [AiErrorCode.CONTENT_FILTERED]: 'error.ai.content_filtered',
  [AiErrorCode.CONTEXT_LENGTH_EXCEEDED]: 'error.ai.context_length_exceeded',
  [AiErrorCode.MODEL_NOT_FOUND]: 'error.ai.model_not_found',
  [AiErrorCode.MODEL_OVERLOADED]: 'error.ai.model_overloaded',
  [AiErrorCode.UNKNOWN]: 'error.ai.unknown',
}

// ==================== Default Error Messages ====================

export const ERROR_MESSAGES: Record<AiErrorCode, string> = {
  [AiErrorCode.UNAUTHORIZED]: 'API 密钥无效或已过期，请检查配置',
  [AiErrorCode.FORBIDDEN]: '访问被拒绝，请检查 API 权限',
  [AiErrorCode.API_KEY_INVALID]: 'API 密钥格式无效',
  [AiErrorCode.API_KEY_MISSING]: '未配置 API 密钥',
  [AiErrorCode.RATE_LIMITED]: '请求过于频繁，请稍后重试',
  [AiErrorCode.QUOTA_EXCEEDED]: 'API 配额已用尽',
  [AiErrorCode.INSUFFICIENT_BALANCE]: '账户余额不足',
  [AiErrorCode.SERVER_ERROR]: '服务器内部错误，请稍后重试',
  [AiErrorCode.SERVICE_UNAVAILABLE]: '服务暂时不可用，请稍后重试',
  [AiErrorCode.BAD_GATEWAY]: '网关错误，请稍后重试',
  [AiErrorCode.NETWORK_ERROR]: '网络连接失败，请检查网络',
  [AiErrorCode.TIMEOUT]: '请求超时，请稍后重试',
  [AiErrorCode.ABORTED]: '请求已取消',
  [AiErrorCode.BAD_REQUEST]: '请求参数错误',
  [AiErrorCode.NOT_FOUND]: '请求的资源不存在',
  [AiErrorCode.CONTENT_FILTERED]: '内容被安全策略过滤',
  [AiErrorCode.CONTEXT_LENGTH_EXCEEDED]: '上下文长度超出模型限制',
  [AiErrorCode.MODEL_NOT_FOUND]: '模型不存在或不可用',
  [AiErrorCode.MODEL_OVERLOADED]: '模型负载过高，请稍后重试',
  [AiErrorCode.UNKNOWN]: '发生未知错误',
}

// ==================== Retryable Errors ====================

const RETRYABLE_ERRORS = new Set([
  AiErrorCode.RATE_LIMITED,
  AiErrorCode.SERVER_ERROR,
  AiErrorCode.SERVICE_UNAVAILABLE,
  AiErrorCode.BAD_GATEWAY,
  AiErrorCode.NETWORK_ERROR,
  AiErrorCode.TIMEOUT,
  AiErrorCode.MODEL_OVERLOADED,
])

// ==================== Provider-Specific Error Patterns ====================

interface ErrorPattern {
  condition: (error: any) => boolean
  code: AiErrorCode
  message?: string
}

// Zhipu (智谱) specific error patterns
const ZHIPU_ERROR_PATTERNS: ErrorPattern[] = [
  {
    condition: (e) => e.error?.code === '1304' || /限额|免费配额|free quota/i.test(e.message),
    code: AiErrorCode.QUOTA_EXCEEDED,
  },
  {
    condition: (e) => (e.status === 429 && e.error?.code === '1113') || /余额不足|insufficient balance/i.test(e.message),
    code: AiErrorCode.INSUFFICIENT_BALANCE,
  },
  {
    condition: (e) => /令牌已过期|AuthenticationError/i.test(e.message),
    code: AiErrorCode.UNAUTHORIZED,
  },
]

// OpenAI specific error patterns
const OPENAI_ERROR_PATTERNS: ErrorPattern[] = [
  {
    condition: (e) => /context_length_exceeded|maximum context length/i.test(e.message),
    code: AiErrorCode.CONTEXT_LENGTH_EXCEEDED,
  },
  {
    condition: (e) => /content_policy_violation|content management policy/i.test(e.message),
    code: AiErrorCode.CONTENT_FILTERED,
  },
  {
    condition: (e) => /model.*not found|does not exist/i.test(e.message),
    code: AiErrorCode.MODEL_NOT_FOUND,
  },
  {
    condition: (e) => /overloaded|capacity/i.test(e.message),
    code: AiErrorCode.MODEL_OVERLOADED,
  },
]

// Anthropic specific error patterns
const ANTHROPIC_ERROR_PATTERNS: ErrorPattern[] = [
  {
    condition: (e) => /overloaded/i.test(e.message),
    code: AiErrorCode.MODEL_OVERLOADED,
  },
  {
    condition: (e) => /output.*blocked|safety/i.test(e.message),
    code: AiErrorCode.CONTENT_FILTERED,
  },
]

// Provider pattern map
const PROVIDER_ERROR_PATTERNS: Record<string, ErrorPattern[]> = {
  zhipu: ZHIPU_ERROR_PATTERNS,
  openai: OPENAI_ERROR_PATTERNS,
  anthropic: ANTHROPIC_ERROR_PATTERNS,
}

// ==================== Error Parsing Functions ====================

/**
 * Parse HTTP status code to error code
 */
function parseStatusCode(status: number): AiErrorCode {
  switch (status) {
    case 400:
      return AiErrorCode.BAD_REQUEST
    case 401:
      return AiErrorCode.UNAUTHORIZED
    case 403:
      return AiErrorCode.FORBIDDEN
    case 404:
      return AiErrorCode.NOT_FOUND
    case 429:
      return AiErrorCode.RATE_LIMITED
    case 500:
      return AiErrorCode.SERVER_ERROR
    case 502:
      return AiErrorCode.BAD_GATEWAY
    case 503:
      return AiErrorCode.SERVICE_UNAVAILABLE
    default:
      if (status >= 500) return AiErrorCode.SERVER_ERROR
      if (status >= 400) return AiErrorCode.BAD_REQUEST
      return AiErrorCode.UNKNOWN
  }
}

/**
 * Extract retry-after header value
 */
function extractRetryAfter(error: any): number | undefined {
  const retryAfter = error.headers?.['retry-after'] || error.retryAfter
  if (retryAfter) {
    const seconds = parseInt(retryAfter, 10)
    if (!isNaN(seconds)) return seconds
  }
  return undefined
}

/**
 * Check if error is a network/fetch error
 */
function isNetworkError(error: any): boolean {
  if (error.name === 'TypeError' && error.message?.includes('fetch')) return true
  if (error.code === 'ECONNREFUSED' || error.code === 'ENOTFOUND') return true
  if (error.message?.includes('network') || error.message?.includes('Network')) return true
  return false
}

/**
 * Check if error is a timeout
 */
function isTimeoutError(error: any): boolean {
  if (error.name === 'AbortError') return true
  if (error.code === 'ETIMEDOUT' || error.code === 'ESOCKETTIMEDOUT') return true
  if (error.message?.includes('timeout') || error.message?.includes('Timeout')) return true
  return false
}

/**
 * Check if error is user-initiated abort
 */
function isAbortError(error: any): boolean {
  if (error.name === 'AbortError' && error.message?.includes('user')) return true
  if (error.code === 'ERR_CANCELED') return true
  return false
}

// ==================== Main Error Parser ====================

/**
 * Parse any error into a standardized AiError
 */
export function parseAiError(
  error: any,
  providerId?: string,
  modelId?: string
): AiError {
  // Already an AiError
  if (error.code && Object.values(AiErrorCode).includes(error.code)) {
    return error as AiError
  }

  // Check for abort first
  if (isAbortError(error)) {
    return {
      code: AiErrorCode.ABORTED,
      message: ERROR_MESSAGES[AiErrorCode.ABORTED],
      retryable: false,
      providerId,
      modelId,
      originalError: error,
    }
  }

  // Check for timeout
  if (isTimeoutError(error)) {
    return {
      code: AiErrorCode.TIMEOUT,
      message: ERROR_MESSAGES[AiErrorCode.TIMEOUT],
      retryable: true,
      providerId,
      modelId,
      originalError: error,
    }
  }

  // Check for network error
  if (isNetworkError(error)) {
    return {
      code: AiErrorCode.NETWORK_ERROR,
      message: ERROR_MESSAGES[AiErrorCode.NETWORK_ERROR],
      retryable: true,
      providerId,
      modelId,
      originalError: error,
    }
  }

  // Check provider-specific patterns
  if (providerId && PROVIDER_ERROR_PATTERNS[providerId]) {
    for (const pattern of PROVIDER_ERROR_PATTERNS[providerId]) {
      if (pattern.condition(error)) {
        return {
          code: pattern.code,
          message: pattern.message || ERROR_MESSAGES[pattern.code],
          status: error.status,
          retryable: RETRYABLE_ERRORS.has(pattern.code),
          retryAfter: extractRetryAfter(error),
          providerId,
          modelId,
          originalError: error,
        }
      }
    }
  }

  // Parse by HTTP status
  const status = error.status || error.statusCode
  if (status) {
    const code = parseStatusCode(status)
    return {
      code,
      message: error.message || ERROR_MESSAGES[code],
      status,
      retryable: RETRYABLE_ERRORS.has(code),
      retryAfter: extractRetryAfter(error),
      providerId,
      modelId,
      originalError: error,
    }
  }

  // Check common error patterns in message
  const message = error.message || String(error)

  if (/401|unauthorized|authentication/i.test(message)) {
    return {
      code: AiErrorCode.UNAUTHORIZED,
      message: ERROR_MESSAGES[AiErrorCode.UNAUTHORIZED],
      retryable: false,
      providerId,
      modelId,
      originalError: error,
    }
  }

  if (/429|rate.?limit|too many requests/i.test(message)) {
    return {
      code: AiErrorCode.RATE_LIMITED,
      message: ERROR_MESSAGES[AiErrorCode.RATE_LIMITED],
      retryable: true,
      retryAfter: extractRetryAfter(error),
      providerId,
      modelId,
      originalError: error,
    }
  }

  // Unknown error
  return {
    code: AiErrorCode.UNKNOWN,
    message: message || ERROR_MESSAGES[AiErrorCode.UNKNOWN],
    retryable: false,
    providerId,
    modelId,
    originalError: error,
  }
}

// ==================== Error Creation Helpers ====================

/**
 * Create an AiError from code
 */
export function createAiError(
  code: AiErrorCode,
  options?: {
    message?: string
    status?: number
    providerId?: string
    modelId?: string
    retryAfter?: number
    originalError?: unknown
  }
): AiError {
  return {
    code,
    message: options?.message || ERROR_MESSAGES[code],
    status: options?.status,
    retryable: RETRYABLE_ERRORS.has(code),
    retryAfter: options?.retryAfter,
    providerId: options?.providerId,
    modelId: options?.modelId,
    i18nKey: ERROR_I18N_KEYS[code],
    originalError: options?.originalError,
  }
}

/**
 * Check if an error is retryable
 */
export function isRetryableError(error: AiError | any): boolean {
  if (error.retryable !== undefined) return error.retryable
  if (error.code && RETRYABLE_ERRORS.has(error.code)) return true
  return false
}

/**
 * Get suggested retry delay in milliseconds
 */
export function getRetryDelay(error: AiError, attempt: number = 1): number {
  // Use retry-after header if available
  if (error.retryAfter) {
    return error.retryAfter * 1000
  }

  // Exponential backoff: 1s, 2s, 4s, 8s, max 30s
  const baseDelay = 1000
  const maxDelay = 30000
  const delay = Math.min(baseDelay * Math.pow(2, attempt - 1), maxDelay)

  // Add jitter (±20%)
  const jitter = delay * 0.2 * (Math.random() * 2 - 1)
  return Math.round(delay + jitter)
}
