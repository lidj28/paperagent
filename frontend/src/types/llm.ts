/**
 * Multi-LLM Provider Type Definitions
 */

// ===== Provider Types =====

export type BuiltInProviderType =
  | 'openai'
  | 'anthropic'
  | 'google'
  | 'deepseek'
  | 'ollama'
  | 'siliconflow'
  | 'yi'
  | 'zhipu'
  | 'newapi'

export type ProviderType = BuiltInProviderType | 'custom'

export interface ModelCapabilities {
  text: boolean
  stream: boolean
  vision: boolean
}

export type EndpointType =
  | 'openai'
  | 'openai-response'
  | 'anthropic'
  | 'gemini'
  | 'openai-image'
  | 'jina-rerank'
  | 'embeddings'

export interface LLMModel {
  id: string
  name: string
  group?: string
  endpointType?: EndpointType
  contextLength: number
  capabilities: ModelCapabilities
  isCustom?: boolean
}

export interface LLMProvider {
  id: string
  type: ProviderType
  name: string
  apiHost: string
  apiKey: string
  models: LLMModel[]
  enabled: boolean
  isBuiltIn: boolean
  createdAt: string
  updatedAt: string
}

export interface ActiveModel {
  providerId: string
  modelId: string
}

// ===== Built-in Provider Config =====

export interface BuiltInProviderConfig {
  type: BuiltInProviderType
  name: string
  defaultApiHost: string
  defaultModels: LLMModel[]
  apiKeyPlaceholder: string
  helpUrl: string
  /** Whether API key is required (false for Ollama) */
  apiKeyRequired: boolean
}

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

export interface TestConnectionResult {
  success: boolean
  error?: string
  models?: LLMModel[]
}
