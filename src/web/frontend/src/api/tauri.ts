/**
 * Tauri Bridge API - Frontend integration with Tauri backend
 *
 * Provides type-safe access to Tauri commands for:
 * - Backend lifecycle management
 * - API key secure storage
 * - Settings persistence
 * - System notifications
 */

// Check if running in Tauri environment
const isTauri = () => {
  return typeof window !== 'undefined' && '__TAURI__' in window;
};

// Tauri invoke wrapper with fallback
async function invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  if (!isTauri()) {
    console.warn(`Tauri not available, skipping command: ${cmd}`);
    throw new Error('Tauri not available');
  }

  // @ts-ignore - Tauri types
  const { invoke: tauriInvoke } = await import('@tauri-apps/api/core');
  return tauriInvoke<T>(cmd, args);
}

// ============ Types ============

export interface AppSettings {
  provider: string;
  model: string;
  api_key_stored: boolean;
  web_tools_enabled: boolean;
  notifications_enabled: boolean;
  top_n: number;
  recommend_threshold: number;
}

export const DEFAULT_SETTINGS: AppSettings = {
  provider: 'anthropic',
  model: 'claude-3-sonnet-20240229',
  api_key_stored: false,
  web_tools_enabled: true,
  notifications_enabled: true,
  top_n: 10,
  recommend_threshold: 70.0,
};

// ============ Backend Management ============

/**
 * Start the FastAPI backend server
 */
export async function startBackend(): Promise<string> {
  return invoke<string>('start_backend');
}

/**
 * Stop the FastAPI backend server
 */
export async function stopBackend(): Promise<string> {
  return invoke<string>('stop_backend');
}

/**
 * Check if backend is healthy
 */
export async function checkBackendHealth(): Promise<boolean> {
  try {
    return await invoke<boolean>('check_backend_health');
  } catch {
    return false;
  }
}

/**
 * Wait for backend to be ready with retries
 */
export async function waitForBackend(maxRetries = 30, intervalMs = 1000): Promise<boolean> {
  for (let i = 0; i < maxRetries; i++) {
    const healthy = await checkBackendHealth();
    if (healthy) return true;
    await new Promise(resolve => setTimeout(resolve, intervalMs));
  }
  return false;
}

// ============ API Key Management ============

/**
 * Store API key securely in Windows Credential Manager
 */
export async function storeApiKey(provider: string, apiKey: string): Promise<void> {
  return invoke('store_api_key', { provider, apiKey });
}

/**
 * Get API key from secure storage
 */
export async function getApiKey(provider: string): Promise<string | null> {
  return invoke<string | null>('get_api_key', { provider });
}

/**
 * Delete API key from secure storage
 */
export async function deleteApiKey(provider: string): Promise<void> {
  return invoke('delete_api_key', { provider });
}

/**
 * Check if API key exists for provider
 */
export async function hasApiKey(provider: string): Promise<boolean> {
  const key = await getApiKey(provider);
  return key !== null && key.length > 0;
}

// ============ Settings Management ============

/**
 * Get application settings
 */
export async function getSettings(): Promise<AppSettings> {
  try {
    return await invoke<AppSettings>('get_settings');
  } catch {
    return DEFAULT_SETTINGS;
  }
}

/**
 * Save application settings
 */
export async function saveSettings(settings: AppSettings): Promise<void> {
  return invoke('save_settings', { settings });
}

// ============ Notifications ============

/**
 * Send system notification
 */
export async function sendNotification(title: string, body: string): Promise<void> {
  return invoke('send_notification', { title, body });
}

/**
 * Send new paper notification
 */
export async function notifyNewPapers(count: number, topPaper?: string): Promise<void> {
  const title = `${count} New Papers Found`;
  const body = topPaper
    ? `Top recommendation: ${topPaper}`
    : 'Check the paper feed for new recommendations';
  return sendNotification(title, body);
}

// ============ Diagnostic ============

/**
 * Export diagnostic package
 */
export async function exportDiagnostic(): Promise<string> {
  return invoke<string>('export_diagnostic');
}

// ============ Environment Detection ============

export { isTauri };

/**
 * Get platform info
 */
export async function getPlatformInfo(): Promise<{ os: string; arch: string; version: string }> {
  if (!isTauri()) {
    return { os: 'web', arch: 'unknown', version: '0.0.0' };
  }

  // @ts-ignore - Tauri types
  const { platform, arch, version } = await import('@tauri-apps/plugin-os');
  return {
    os: await platform(),
    arch: await arch(),
    version: await version(),
  };
}
