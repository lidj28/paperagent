/**
 * Enhanced Provider Type Definitions
 * Aligned with Cherry-Studio architecture
 */

// ==================== Provider Types ====================

/**
 * Built-in provider types — 对齐国内外主流厂商
 * 其余服务可通过 'custom' 或 NewAPI 中转接入
 */
export type BuiltInProviderType =
  // 国际主流
  | 'openai'       // OpenAI
  | 'anthropic'    // Anthropic Claude
  | 'google'       // Google Gemini
  | 'xai'          // xAI Grok
  | 'mistral'      // Mistral AI
  | 'openrouter'   // OpenRouter (聚合多模型)
  // 国内主流
  | 'deepseek'     // DeepSeek
  | 'moonshot'     // Kimi (月之暗面)
  | 'zhipu'        // 智谱 GLM
  | 'dashscope'    // 通义千问 (阿里云百炼)
  | 'doubao'       // 豆包 (火山方舟)
  | 'hunyuan'      // 腾讯混元
  | 'minimax'      // MiniMax
  | 'spark'        // 讯飞星火
  | 'siliconflow'  // 硅基流动 (聚合)
  // 本地 / 中转
  | 'ollama'       // Ollama (Local)
  | 'newapi'       // NewAPI/OneAPI (自定义中转)

export type ProviderType = BuiltInProviderType | 'custom'

// ==================== Provider Capabilities ====================

/**
 * Provider-level capabilities
 */
export interface ProviderCapabilities {
  /** Supports streaming responses */
  streaming: boolean
  /** Supports function/tool calling */
  functionCall: boolean
  /** Supports vision/image input */
  vision: boolean
  /** Supports embeddings API */
  embeddings: boolean
  /** Supports audio input */
  audio: boolean
  /** Supports reasoning effort parameter (o1 models) */
  reasoningEffort: boolean
  /** Supports web search integration */
  webSearch: boolean
}

/**
 * Model-level capabilities
 */
export interface ModelCapabilities {
  /** Supports text generation */
  text: boolean
  /** Supports streaming */
  stream: boolean
  /** Supports vision/image input */
  vision: boolean
  /** Supports function/tool calling */
  functionCall: boolean
  /** Supports embeddings generation */
  embedding: boolean
  /** Is a reasoning model (o1, etc.) */
  reasoning: boolean
}

// ==================== API Configuration ====================

/**
 * Core endpoint types - determines which adapter to use
 * Following Cherry-Studio's simplified approach:
 * - Most providers use OpenAI-compatible API format
 * - Only 4 core adapter types needed
 */
export type EndpointType =
  | 'openai'            // OpenAI-compatible Chat Completions API (used by ~90% of providers)
  | 'openai-response'   // OpenAI Responses API (o1/o3/gpt-5+ models via /v1/responses)
  | 'anthropic'         // Anthropic Claude API
  | 'gemini'            // Google Gemini API
  | 'ollama'            // Ollama local (OpenAI-compatible with special handling)

// ==================== Provider API Options ====================

/**
 * Provider-specific API behavior flags
 * Mirrors cherry-studio's ProviderApiOptions for compatibility quirks
 */
export interface ProviderApiOptions {
  /** Provider does not support array content (e.g., some smaller providers) */
  isNotSupportArrayContent?: boolean
  /** Provider does not support stream_options.include_usage */
  isNotSupportStreamOptions?: boolean
  /** Provider supports developer role (OpenAI o1+) */
  isSupportDeveloperRole?: boolean
  /** Provider supports service tier selection */
  isSupportServiceTier?: boolean
  /** Provider does not support extended thinking / enable_thinking */
  isNotSupportEnableThinking?: boolean
  /** Provider does not support system message role */
  isNotSupportSystemRole?: boolean
}

// ==================== Model Definition ====================

/**
 * Pricing information per 1M tokens
 */
export interface ModelPricing {
  /** Input price per 1M tokens */
  input: number
  /** Output price per 1M tokens */
  output: number
  /** Currency code */
  currency: 'USD' | 'CNY'
}

/**
 * LLM Model definition
 */
export interface Model {
  /** Unique model identifier */
  id: string
  /** Display name */
  name: string
  /** Provider this model belongs to */
  providerId: string
  /** Model group/family (e.g., "GPT-4", "Claude 3") */
  group?: string
  /** Endpoint type for API calls */
  endpointType?: EndpointType
  /** Context window size in tokens */
  contextLength: number
  /** Maximum output tokens */
  maxOutputTokens?: number
  /** Model capabilities */
  capabilities: ModelCapabilities
  /** Pricing information */
  pricing?: ModelPricing
  /** Is user-defined custom model */
  isCustom?: boolean
  /** Model description */
  description?: string
  /** Release date */
  releaseDate?: string
  /** Is deprecated */
  deprecated?: boolean
}

// ==================== Provider Definition ====================

/**
 * LLM Provider configuration
 */
export interface Provider {
  /** Unique provider ID */
  id: string
  /** Provider type */
  type: ProviderType
  /** Display name */
  name: string
  /** API host URL (OpenAI-compatible endpoint) */
  apiHost: string
  /** Anthropic-specific API host (dual endpoint support) */
  anthropicApiHost?: string
  /** API key (encrypted in storage) */
  apiKey: string
  /** API version (e.g., Azure OpenAI) */
  apiVersion?: string
  /** Available models */
  models: Model[]
  /** Is provider enabled */
  enabled: boolean
  /** Is system built-in provider */
  isBuiltIn: boolean
  /** Provider capabilities */
  capabilities?: ProviderCapabilities
  /** Custom headers for API requests */
  customHeaders?: Record<string, string>
  /** API timeout in ms */
  timeout?: number
  /** Sort order for display */
  sortOrder?: number
  /** Provider logo/icon URL */
  logo?: string
  /** Service tier (OpenAI) */
  serviceTier?: 'auto' | 'default' | 'flex' | 'priority'
  /** Authentication type */
  authType?: 'apiKey' | 'oauth'
  /** Provider-specific API behavior options */
  apiOptions?: ProviderApiOptions
  /** Rate limit (requests per minute) */
  rateLimit?: number
  /** User notes */
  notes?: string
  /** Created timestamp */
  createdAt: string
  /** Updated timestamp */
  updatedAt: string
}

/**
 * Currently active model selection
 */
export interface ActiveModel {
  providerId: string
  modelId: string
}

// ==================== Built-in Provider Config ====================

/**
 * Built-in provider configuration template
 */
export interface BuiltInProviderConfig {
  type: BuiltInProviderType
  name: string
  defaultApiHost: string
  /** Anthropic-specific API host (for dual endpoint providers) */
  defaultAnthropicApiHost?: string
  defaultModels: Model[]
  apiKeyPlaceholder: string
  helpUrl: string
  /** Whether API key is required */
  apiKeyRequired: boolean
  /** Default capabilities */
  capabilities: ProviderCapabilities
  /** Logo URL */
  logo?: string
  /** Endpoint type */
  endpointType: EndpointType
  /** Default API options / compatibility flags */
  apiOptions?: ProviderApiOptions
}

// ==================== Connection Test ====================

export interface TestConnectionResult {
  success: boolean
  error?: string
  models?: Model[]
  latency?: number
}

// ==================== Default Capabilities ====================

export const DEFAULT_PROVIDER_CAPABILITIES: ProviderCapabilities = {
  streaming: true,
  functionCall: false,
  vision: false,
  embeddings: false,
  audio: false,
  reasoningEffort: false,
  webSearch: false,
}
