/**
 * AI Service Logger
 *
 * Configurable logging for AI requests and responses.
 * Can be enabled/disabled via settings.
 */

// ==================== Types ====================

export type LogLevel = 'debug' | 'info' | 'warn' | 'error'

export interface LoggerConfig {
  enabled: boolean
  level: LogLevel
  logRequests: boolean
  logResponses: boolean
  logChunks: boolean
  logErrors: boolean
  maxPayloadLength: number
  redactApiKeys: boolean
}

export interface RequestLogEntry {
  timestamp: number
  requestId: string
  provider: string
  model: string
  endpoint: string
  method: string
  headers?: Record<string, string>
  body?: unknown
  duration?: number
}

export interface ResponseLogEntry {
  timestamp: number
  requestId: string
  status: number
  statusText?: string
  headers?: Record<string, string>
  body?: unknown
  duration: number
}

export interface ChunkLogEntry {
  timestamp: number
  requestId: string
  chunkIndex: number
  chunkType: string
  content?: string
}

export interface ErrorLogEntry {
  timestamp: number
  requestId: string
  error: {
    code: string
    message: string
    status?: number
    stack?: string
  }
}

// ==================== Default Config ====================

const DEFAULT_CONFIG: LoggerConfig = {
  enabled: import.meta.env.DEV,
  level: 'debug',
  logRequests: true,
  logResponses: true,
  logChunks: false, // Disabled by default due to volume
  logErrors: true,
  maxPayloadLength: 2000,
  redactApiKeys: true,
}

// ==================== Logger Class ====================

class AiLogger {
  private config: LoggerConfig = { ...DEFAULT_CONFIG }
  private requestCounter = 0

  /**
   * Update logger configuration
   */
  configure(config: Partial<LoggerConfig>): void {
    this.config = { ...this.config, ...config }
  }

  /**
   * Get current configuration
   */
  getConfig(): LoggerConfig {
    return { ...this.config }
  }

  /**
   * Enable/disable logging
   */
  setEnabled(enabled: boolean): void {
    this.config.enabled = enabled
  }

  /**
   * Generate unique request ID
   */
  generateRequestId(): string {
    this.requestCounter++
    return `req_${Date.now()}_${this.requestCounter}`
  }

  /**
   * Log a request
   */
  logRequest(entry: Omit<RequestLogEntry, 'timestamp'>): void {
    if (!this.config.enabled || !this.config.logRequests) return

    const logEntry: RequestLogEntry = {
      ...entry,
      timestamp: Date.now(),
      headers: this.redactHeaders(entry.headers),
      body: this.truncatePayload(entry.body),
    }

    this.log('info', `[AI Request] ${entry.provider}/${entry.model}`, logEntry)
  }

  /**
   * Log a response
   */
  logResponse(entry: Omit<ResponseLogEntry, 'timestamp'>): void {
    if (!this.config.enabled || !this.config.logResponses) return

    const logEntry: ResponseLogEntry = {
      ...entry,
      timestamp: Date.now(),
      body: this.truncatePayload(entry.body),
    }

    const level = entry.status >= 400 ? 'warn' : 'info'
    this.log(level, `[AI Response] ${entry.status} (${entry.duration}ms)`, logEntry)
  }

  /**
   * Log a stream chunk
   */
  logChunk(entry: Omit<ChunkLogEntry, 'timestamp'>): void {
    if (!this.config.enabled || !this.config.logChunks) return

    const logEntry: ChunkLogEntry = {
      ...entry,
      timestamp: Date.now(),
      content: this.truncateString(entry.content),
    }

    this.log('debug', `[AI Chunk] ${entry.chunkType}`, logEntry)
  }

  /**
   * Log an error
   */
  logError(entry: Omit<ErrorLogEntry, 'timestamp'>): void {
    if (!this.config.enabled || !this.config.logErrors) return

    const logEntry: ErrorLogEntry = {
      ...entry,
      timestamp: Date.now(),
    }

    this.log('error', `[AI Error] ${entry.error.code}: ${entry.error.message}`, logEntry)
  }

  /**
   * Log request start (returns function to log completion)
   */
  startRequest(
    requestId: string,
    provider: string,
    model: string,
    endpoint: string,
    body?: unknown
  ): (status: number, responseBody?: unknown) => void {
    const startTime = Date.now()

    this.logRequest({
      requestId,
      provider,
      model,
      endpoint,
      method: 'POST',
      body,
    })

    return (status: number, responseBody?: unknown) => {
      this.logResponse({
        requestId,
        status,
        body: responseBody,
        duration: Date.now() - startTime,
      })
    }
  }

  // ==================== Private Methods ====================

  private log(level: LogLevel, message: string, data?: unknown): void {
    if (!this.shouldLog(level)) return

    const prefix = `[${new Date().toISOString()}]`

    switch (level) {
      case 'debug':
        console.debug(prefix, message, data)
        break
      case 'info':
        console.info(prefix, message, data)
        break
      case 'warn':
        console.warn(prefix, message, data)
        break
      case 'error':
        console.error(prefix, message, data)
        break
    }
  }

  private shouldLog(level: LogLevel): boolean {
    const levels: LogLevel[] = ['debug', 'info', 'warn', 'error']
    const configLevelIndex = levels.indexOf(this.config.level)
    const messageLevelIndex = levels.indexOf(level)
    return messageLevelIndex >= configLevelIndex
  }

  private redactHeaders(headers?: Record<string, string>): Record<string, string> | undefined {
    if (!headers || !this.config.redactApiKeys) return headers

    const redacted = { ...headers }
    const sensitiveKeys = ['authorization', 'x-api-key', 'api-key', 'bearer']

    for (const key of Object.keys(redacted)) {
      if (sensitiveKeys.some((sk) => key.toLowerCase().includes(sk))) {
        const value = redacted[key]
        if (value && value.length > 8) {
          redacted[key] = value.slice(0, 4) + '****' + value.slice(-4)
        } else {
          redacted[key] = '****'
        }
      }
    }

    return redacted
  }

  private truncatePayload(payload: unknown): unknown {
    if (!payload) return payload

    const str = typeof payload === 'string' ? payload : JSON.stringify(payload)
    if (str.length <= this.config.maxPayloadLength) {
      return payload
    }

    if (typeof payload === 'string') {
      return str.slice(0, this.config.maxPayloadLength) + `... [truncated ${str.length - this.config.maxPayloadLength} chars]`
    }

    return {
      _truncated: true,
      _originalLength: str.length,
      preview: str.slice(0, this.config.maxPayloadLength),
    }
  }

  private truncateString(str?: string): string | undefined {
    if (!str) return str
    if (str.length <= 200) return str
    return str.slice(0, 200) + '...'
  }
}

// ==================== Singleton Export ====================

export const aiLogger = new AiLogger()

// ==================== Convenience Functions ====================

/**
 * Configure AI logger
 */
export function configureAiLogger(config: Partial<LoggerConfig>): void {
  aiLogger.configure(config)
}

/**
 * Enable/disable AI logging
 */
export function setAiLoggingEnabled(enabled: boolean): void {
  aiLogger.setEnabled(enabled)
}

/**
 * Create a request logger that tracks timing
 */
export function createRequestLogger(
  provider: string,
  model: string,
  endpoint: string,
  body?: unknown
): {
  requestId: string
  complete: (status: number, responseBody?: unknown) => void
  logChunk: (chunkType: string, content?: string) => void
  logError: (code: string, message: string, status?: number) => void
} {
  const requestId = aiLogger.generateRequestId()
  let chunkIndex = 0

  const complete = aiLogger.startRequest(requestId, provider, model, endpoint, body)

  return {
    requestId,
    complete,
    logChunk: (chunkType: string, content?: string) => {
      aiLogger.logChunk({
        requestId,
        chunkIndex: chunkIndex++,
        chunkType,
        content,
      })
    },
    logError: (code: string, message: string, status?: number) => {
      aiLogger.logError({
        requestId,
        error: { code, message, status },
      })
    },
  }
}
