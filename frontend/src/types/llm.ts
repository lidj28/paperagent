/**
 * Multi-LLM Provider Type Definitions
 *
 * Re-exports from provider.ts for backward compatibility
 */

// Re-export all types from the new provider module
export type {
  BuiltInProviderType,
  ProviderType,
  ProviderCapabilities,
  ModelCapabilities,
  EndpointType,
  Model,
  Provider,
  ActiveModel,
  BuiltInProviderConfig,
  TestConnectionResult,
  ModelPricing,
  ProviderGroup,
  ProviderApiOptions,
} from './provider'

export {
  PROVIDER_GROUPS,
  DEFAULT_PROVIDER_CAPABILITIES,
  DEFAULT_MODEL_CAPABILITIES,
  isEmbeddingModel,
  isVisionModel,
  isReasoningModel,
  isFunctionCallModel,
} from './provider'

// Legacy type aliases for backward compatibility
import type { Model, Provider } from './provider'

/** @deprecated Use Model instead */
export type LLMModel = Model

/** @deprecated Use Provider instead */
export type LLMProvider = Provider

// ===== Chat Types =====

export interface ChatContentBlock {
  type: 'text' | 'image'
  text?: string
  imageUrl?: string
}

export type ChatContent = string | ChatContentBlock[]

export interface ChatMessage {
  role: 'user' | 'assistant' | 'system'
  content: ChatContent
}

export interface StreamCallbacks {
  onToken: (token: string) => void
  onDone: () => void
  onError: (error: Error) => void
}

export interface ChatRequest {
  messages: ChatMessage[]
  model: string
  stream?: boolean
  maxTokens?: number
  temperature?: number
}

// ===== Connection Test =====

// Note: TestConnectionResult is already exported from './provider'
// This local interface is for backwards compatibility with different field types
export interface LegacyTestConnectionResult {
  success: boolean
  error?: string
  models?: LLMModel[]
}
