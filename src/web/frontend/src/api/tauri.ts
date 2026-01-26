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

  // @ts-ignore - Tauri module only available at runtime
  const module = await import(/* @vite-ignore */ '@tauri-apps/api/core');
  return module.invoke(cmd, args) as Promise<T>;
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

export interface HealthInfo {
  status: string;
  backend_running: boolean;
  api_reachable: boolean;
  uptime_seconds: number | null;
  components: Record<string, unknown> | null;
  error: string | null;
}

export interface BackendStartupProgress {
  attempt: number;
  max_retries: number;
  status: string;
  delay_ms?: number;
}

export interface BackendReadyEvent {
  status: string;
  attempts: number;
}

export interface BackendFailedEvent {
  status: string;
  error?: string;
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
 * Check backend health - returns detailed info
 */
export async function checkBackendHealth(): Promise<HealthInfo> {
  try {
    return await invoke<HealthInfo>('check_backend_health');
  } catch {
    return {
      status: 'unknown',
      backend_running: false,
      api_reachable: false,
      uptime_seconds: null,
      components: null,
      error: 'Tauri not available',
    };
  }
}

/**
 * Quick boolean health check
 */
export async function checkBackendAlive(): Promise<boolean> {
  try {
    return await invoke<boolean>('check_backend_health_simple');
  } catch {
    return false;
  }
}

/**
 * Wait for backend to be ready with retries (Tauri-native with exponential backoff)
 */
export async function waitForBackendReady(
  maxRetries?: number,
  initialDelayMs?: number
): Promise<HealthInfo> {
  return invoke<HealthInfo>('wait_for_backend_ready', {
    maxRetries: maxRetries ?? 30,
    initialDelayMs: initialDelayMs ?? 500,
  });
}

/**
 * Wait for backend to be ready with retries (frontend fallback for non-Tauri)
 */
export async function waitForBackend(maxRetries = 30, intervalMs = 1000): Promise<boolean> {
  for (let i = 0; i < maxRetries; i++) {
    const health = await checkBackendHealth();
    if (health.api_reachable) return true;
    await new Promise(resolve => setTimeout(resolve, intervalMs));
  }
  return false;
}

/**
 * Listen for backend startup events (Tauri only)
 */
export async function onBackendStartupProgress(
  callback: (progress: BackendStartupProgress) => void
): Promise<(() => void) | null> {
  if (!isTauri()) return null;
  try {
    // @ts-ignore - Tauri module only available at runtime
    const { listen } = await import(/* @vite-ignore */ '@tauri-apps/api/event');
    const unlisten = await listen('backend-startup-progress', (event: { payload: BackendStartupProgress }) => {
      callback(event.payload);
    });
    return unlisten;
  } catch {
    return null;
  }
}

/**
 * Listen for backend ready event (Tauri only)
 */
export async function onBackendReady(
  callback: (event: BackendReadyEvent) => void
): Promise<(() => void) | null> {
  if (!isTauri()) return null;
  try {
    // @ts-ignore - Tauri module only available at runtime
    const { listen } = await import(/* @vite-ignore */ '@tauri-apps/api/event');
    const unlisten = await listen('backend-ready', (event: { payload: BackendReadyEvent }) => {
      callback(event.payload);
    });
    return unlisten;
  } catch {
    return null;
  }
}

/**
 * Listen for backend startup failure (Tauri only)
 */
export async function onBackendFailed(
  callback: (event: BackendFailedEvent) => void
): Promise<(() => void) | null> {
  if (!isTauri()) return null;
  try {
    // @ts-ignore - Tauri module only available at runtime
    const { listen } = await import(/* @vite-ignore */ '@tauri-apps/api/event');
    const unlisten = await listen('backend-startup-failed', (event: { payload: BackendFailedEvent }) => {
      callback(event.payload);
    });
    return unlisten;
  } catch {
    return null;
  }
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

  try {
    // @ts-ignore - Tauri module only available at runtime
    const { platform, arch, version } = await import(/* @vite-ignore */ '@tauri-apps/plugin-os');
    return {
      os: await platform(),
      arch: await arch(),
      version: await version(),
    };
  } catch {
    return { os: 'web', arch: 'unknown', version: '0.0.0' };
  }
}
