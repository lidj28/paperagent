/**
 * Provider Logo and Branding Configuration
 *
 * Maps provider IDs to their logo URLs and brand colors.
 * Based on Cherry-Studio's provider assets.
 */

// ==================== Logo URLs ====================

/**
 * Provider logo URLs
 * Using CDN-hosted SVG logos for consistency
 */
export const PROVIDER_LOGOS: Record<string, string> = {
  // International providers
  openai: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/openai.png',
  anthropic: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/anthropic.png',
  google: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/google.png',
  gemini: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/gemini.png',
  openrouter: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/openrouter.png',
  mistral: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/mistral.png',
  groq: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/groq.png',
  perplexity: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/perplexity.png',
  cohere: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/cohere.png',
  together: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/together.png',
  fireworks: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/fireworks.png',

  // China providers
  deepseek: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/deepseek.png',
  siliconflow: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/siliconcloud.png',
  zhipu: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/zhipu.png',
  moonshot: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/moonshot.png',
  baichuan: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/baichuan.png',
  qwen: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/qwen.png',
  dashscope: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/qwen.png',
  doubao: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/doubao.png',
  minimax: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/minimax.png',
  stepfun: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/stepfun.png',
  yi: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/yi.png',
  hunyuan: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/hunyuan.png',

  // Local/Self-hosted
  ollama: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/ollama.png',
  lmstudio: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/lmstudio.png',

  // Custom/API aggregators
  newapi: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/openai.png',
  oneapi: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/openai.png',

  // Cloud providers
  azure: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/azure.png',
  'azure-openai': 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/azure.png',
  aws: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/aws.png',
  'aws-bedrock': 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/bedrock.png',
  vertexai: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/google.png',

  // Default fallback
  custom: 'https://cdn.jsdelivr.net/gh/lobehub/lobe-icons@latest/packages/static-png/dark/openai.png',
}

// ==================== Brand Colors ====================

/**
 * Provider brand colors for UI theming
 */
export const PROVIDER_COLORS: Record<string, { primary: string; secondary: string }> = {
  openai: { primary: '#10a37f', secondary: '#1a7f64' },
  anthropic: { primary: '#d4a27f', secondary: '#b8956e' },
  google: { primary: '#4285f4', secondary: '#3367d6' },
  gemini: { primary: '#8e75b2', secondary: '#7a5fa0' },
  openrouter: { primary: '#6366f1', secondary: '#4f46e5' },
  deepseek: { primary: '#4d6bfe', secondary: '#3d5afe' },
  siliconflow: { primary: '#7c3aed', secondary: '#6d28d9' },
  zhipu: { primary: '#3b82f6', secondary: '#2563eb' },
  moonshot: { primary: '#f59e0b', secondary: '#d97706' },
  ollama: { primary: '#ffffff', secondary: '#e5e5e5' },
  mistral: { primary: '#ff7000', secondary: '#e56300' },
  groq: { primary: '#f55036', secondary: '#dc3d26' },
  custom: { primary: '#6b7280', secondary: '#4b5563' },
}

// ==================== Helper Functions ====================

/**
 * Get provider logo URL
 */
export function getProviderLogo(providerId: string): string {
  const normalizedId = providerId.toLowerCase().replace(/[-_\s]/g, '')
  return PROVIDER_LOGOS[normalizedId] || PROVIDER_LOGOS[providerId] || PROVIDER_LOGOS.custom
}

/**
 * Get provider brand colors
 */
export function getProviderColors(providerId: string): { primary: string; secondary: string } {
  const normalizedId = providerId.toLowerCase().replace(/[-_\s]/g, '')
  return PROVIDER_COLORS[normalizedId] || PROVIDER_COLORS[providerId] || PROVIDER_COLORS.custom
}

/**
 * Get provider display name
 */
export function getProviderDisplayName(providerId: string): string {
  const displayNames: Record<string, string> = {
    openai: 'OpenAI',
    anthropic: 'Anthropic',
    google: 'Google',
    gemini: 'Google Gemini',
    openrouter: 'OpenRouter',
    deepseek: 'DeepSeek',
    siliconflow: '硅基流动',
    zhipu: '智谱 AI',
    moonshot: 'Moonshot',
    baichuan: '百川',
    qwen: '通义千问',
    dashscope: '阿里云百炼',
    doubao: '豆包',
    minimax: 'MiniMax',
    stepfun: '阶跃星辰',
    yi: '零一万物',
    hunyuan: '腾讯混元',
    ollama: 'Ollama',
    lmstudio: 'LM Studio',
    newapi: 'NewAPI',
    oneapi: 'OneAPI',
    azure: 'Azure OpenAI',
    'azure-openai': 'Azure OpenAI',
    aws: 'AWS Bedrock',
    'aws-bedrock': 'AWS Bedrock',
    vertexai: 'Vertex AI',
    mistral: 'Mistral AI',
    groq: 'Groq',
    perplexity: 'Perplexity',
    cohere: 'Cohere',
    together: 'Together AI',
    fireworks: 'Fireworks AI',
  }

  return displayNames[providerId.toLowerCase()] || providerId
}

/**
 * Get provider help/documentation URL
 */
export function getProviderHelpUrl(providerId: string): string {
  const helpUrls: Record<string, string> = {
    openai: 'https://platform.openai.com/docs',
    anthropic: 'https://docs.anthropic.com',
    google: 'https://ai.google.dev/docs',
    gemini: 'https://ai.google.dev/docs',
    openrouter: 'https://openrouter.ai/docs',
    deepseek: 'https://platform.deepseek.com/docs',
    siliconflow: 'https://docs.siliconflow.cn',
    zhipu: 'https://open.bigmodel.cn/dev/api',
    moonshot: 'https://platform.moonshot.cn/docs',
    ollama: 'https://ollama.ai/docs',
    mistral: 'https://docs.mistral.ai',
    groq: 'https://console.groq.com/docs',
  }

  return helpUrls[providerId.toLowerCase()] || ''
}
