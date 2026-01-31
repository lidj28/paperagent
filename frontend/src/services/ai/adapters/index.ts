/**
 * AI Service Adapters Index
 * Factory for creating provider-specific adapters
 */

import type { Provider, Model, EndpointType } from '@/types/provider'
import { AiExecutor } from '../executor'
import { OpenAIAdapter, createOpenAIAdapter } from './openai'
import { OpenAIResponsesAdapter, createOpenAIResponsesAdapter } from './openai-responses'
import { AnthropicAdapter, createAnthropicAdapter } from './anthropic'
import { GeminiAdapter, createGeminiAdapter } from './gemini'

export { OpenAIAdapter, createOpenAIAdapter }
export { OpenAIResponsesAdapter, createOpenAIResponsesAdapter }
export { AnthropicAdapter, createAnthropicAdapter }
export { GeminiAdapter, createGeminiAdapter }

/**
 * Create an adapter for the given provider and model
 * Uses simplified endpoint types: openai, openai-response, anthropic, gemini, ollama
 */
export function createAdapter(provider: Provider, model: Model): AiExecutor {
  // Determine endpoint type from model or provider
  const endpointType = model.endpointType || getDefaultEndpointType(provider.type)

  switch (endpointType) {
    case 'openai-response':
      // OpenAI Responses API for o1/o3/gpt-5+ models
      return createOpenAIResponsesAdapter(provider, model)

    case 'anthropic':
      return createAnthropicAdapter(provider, model)

    case 'gemini':
      return createGeminiAdapter(provider, model)

    case 'openai':
    case 'ollama':
    default:
      // OpenAI, Ollama, and all compatible providers use OpenAI adapter
      return createOpenAIAdapter(provider, model)
  }
}

/**
 * Get default endpoint type for a provider
 * Maps provider type to one of the 4 core endpoint types
 */
function getDefaultEndpointType(providerType: string): EndpointType {
  switch (providerType) {
    case 'anthropic':
      return 'anthropic'
    case 'google':
      return 'gemini'
    case 'ollama':
      return 'ollama'
    default:
      // All other providers use OpenAI-compatible API
      return 'openai'
  }
}

/**
 * Check if a provider type uses OpenAI-compatible API
 */
export function isOpenAICompatible(providerType: string): boolean {
  return ![
    'anthropic',
    'google',
  ].includes(providerType)
}
