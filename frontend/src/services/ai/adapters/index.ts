/**
 * AI Service Adapters Index
 * Factory for creating provider-specific adapters
 */

import type { Provider, Model, EndpointType } from '@/types/provider'
import { AiExecutor } from '../executor'
import { OpenAIAdapter, createOpenAIAdapter } from './openai'
import { AnthropicAdapter, createAnthropicAdapter } from './anthropic'
import { GeminiAdapter, createGeminiAdapter } from './gemini'

export { OpenAIAdapter, createOpenAIAdapter }
export { AnthropicAdapter, createAnthropicAdapter }
export { GeminiAdapter, createGeminiAdapter }

/**
 * Create an adapter for the given provider and model
 */
export function createAdapter(provider: Provider, model: Model): AiExecutor {
  // Determine endpoint type from model or provider
  const endpointType = model.endpointType || getDefaultEndpointType(provider.type)

  switch (endpointType) {
    case 'anthropic':
      return createAnthropicAdapter(provider, model)

    case 'gemini':
      return createGeminiAdapter(provider, model)

    case 'openai':
    case 'openai-responses':
    case 'azure-openai':
    case 'ollama':
    default:
      // Most providers use OpenAI-compatible API
      return createOpenAIAdapter(provider, model)
  }
}

/**
 * Get default endpoint type for a provider
 */
function getDefaultEndpointType(providerType: string): EndpointType {
  switch (providerType) {
    case 'anthropic':
      return 'anthropic'
    case 'google':
      return 'gemini'
    case 'ollama':
      return 'ollama'
    case 'azure-openai':
      return 'azure-openai'
    default:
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
