/**
 * MCP Store
 * Reactive state management for MCP servers and tools
 * Bridges the backend API with Vue components
 */

import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import * as mcpApi from '@/api/mcp'
import type {
    MCPServer,
    MCPTool,
    MCPSettings,
    MCPSettingsUpdate
} from '@/api/mcp'

// 默认设置
const DEFAULT_SETTINGS: MCPSettings = {
    trustMode: 'prompt',
    autoStartEnabled: true,
}

export const useMcpStore = defineStore('mcp', () => {
    // ==================== State ====================

    const servers = ref<MCPServer[]>([])
    const tools = ref<MCPTool[]>([])
    const settings = ref<MCPSettings>({ ...DEFAULT_SETTINGS })
    const initialized = ref(false)
    const loading = ref(false)
    const error = ref<string | null>(null)
    const initPromise = ref<Promise<void> | null>(null)

    // SSE connection state
    const eventSource = ref<EventSource | null>(null)
    const sseConnected = ref(false)
    const pendingApprovalsCount = ref(0)
    const activeTasksCount = ref(0)

    // ==================== Getters ====================

    const runningServers = computed(() =>
        servers.value.filter(s => s.running)
    )
    const toolCount = computed(() => tools.value.length)

    const getToolsByServer = computed(() => (serverName: string) =>
        tools.value.filter(t => t.server === serverName)
    )

    // ==================== Actions ====================

    /**
     * Initialize MCP state from backend
     * Returns existing promise if initialization is in progress
     */
    async function initialize(): Promise<void> {
        // If already loading, wait for existing promise
        if (loading.value && initPromise.value) {
            return initPromise.value
        }

        loading.value = true
        error.value = null

        const doInit = async () => {
            try {
                const result = await mcpApi.listServers()
                servers.value = result.servers
                initialized.value = result.initialized

                // Always load tools if there are running servers
                // (tools may exist even if not fully "initialized")
                if (result.initialized || result.servers.some(s => s.running)) {
                    await refreshTools()
                }

                // Auto-connect SSE for real-time updates (idempotent)
                connectSSE()
            } catch (e) {
                error.value = e instanceof Error ? e.message : String(e)
                console.error('[MCP Store] Initialize failed:', e)
            } finally {
                loading.value = false
                initPromise.value = null
            }
        }

        initPromise.value = doInit()
        return initPromise.value
    }

    /**
     * Refresh tools from backend
     */
    async function refreshTools(): Promise<void> {
        try {
            const result = await mcpApi.listTools()
            tools.value = result.tools
        } catch (e) {
            console.error('[MCP Store] Refresh tools failed:', e)
        }
    }

    // ==================== Settings Actions ====================

    /**
     * Load settings from backend
     */
    async function loadSettings(): Promise<MCPSettings> {
        const result = await mcpApi.getSettings()
        settings.value = result
        return result
    }

    /**
     * Save settings to backend
     */
    async function saveSettings(updates: MCPSettingsUpdate): Promise<boolean> {
        try {
            const result = await mcpApi.updateSettings(updates)
            settings.value = result.settings
            return true
        } catch (e) {
            error.value = e instanceof Error ? e.message : String(e)
            console.error('[MCP Store] Save settings failed:', e)
            return false
        }
    }

    /**
     * Reset settings to defaults
     */
    async function resetSettingsToDefaults(): Promise<boolean> {
        try {
            const result = await mcpApi.resetSettings()
            settings.value = result.settings
            return true
        } catch (e) {
            error.value = e instanceof Error ? e.message : String(e)
            console.error('[MCP Store] Reset settings failed:', e)
            return false
        }
    }

    // ==================== SSE Real-time Events ====================

    /**
     * Connect to SSE event stream for real-time updates
     */
    function connectSSE(): void {
        if (eventSource.value) {
            console.log('[MCP Store] SSE already connected')
            return
        }

        try {
            const es = new EventSource('/api/mcp/events')

            es.addEventListener('server_status', (event: MessageEvent) => {
                try {
                    const data = JSON.parse(event.data)
                    const server = servers.value.find(s => s.name === data.name)
                    if (server) {
                        server.running = data.running
                        server.error = data.error || undefined
                        server.tools_count = data.tools_count
                    } else {
                        // New server not in store yet, reload full list
                        mcpApi.listServers().then(result => {
                            servers.value = result.servers
                        })
                    }
                    // Refresh tools when server status changes
                    refreshTools()
                } catch (e) {
                    console.error('[MCP Store] SSE parse error:', e)
                }
            })

            es.addEventListener('server_removed', (event: MessageEvent) => {
                try {
                    const data = JSON.parse(event.data)
                    servers.value = servers.value.filter(s => s.name !== data.name)
                } catch (e) {
                    console.error('[MCP Store] SSE parse error:', e)
                }
            })

            es.addEventListener('approvals_update', (event: MessageEvent) => {
                try {
                    const data = JSON.parse(event.data)
                    pendingApprovalsCount.value = data.pending_count
                } catch (e) {
                    console.error('[MCP Store] SSE parse error:', e)
                }
            })

            es.addEventListener('tasks_update', (event: MessageEvent) => {
                try {
                    const data = JSON.parse(event.data)
                    activeTasksCount.value = data.active_count
                } catch (e) {
                    console.error('[MCP Store] SSE parse error:', e)
                }
            })

            es.addEventListener('heartbeat', () => {
                // Heartbeat received, connection is alive
                sseConnected.value = true
            })

            es.addEventListener('error', () => {
                console.warn('[MCP Store] SSE error, reconnecting...')
                sseConnected.value = false
            })

            es.onerror = () => {
                sseConnected.value = false
                // EventSource will automatically reconnect
            }

            es.onopen = () => {
                console.log('[MCP Store] SSE connected')
                sseConnected.value = true
            }

            eventSource.value = es
        } catch (e) {
            console.error('[MCP Store] SSE connection failed:', e)
        }
    }

    return {
        // State
        servers,
        tools,
        settings,
        initialized,
        loading,
        error,
        sseConnected,
        pendingApprovalsCount,
        activeTasksCount,

        // Getters
        runningServers,
        toolCount,
        getToolsByServer,

        // Actions
        initialize,
        refreshTools,

        // Settings Actions
        loadSettings,
        saveSettings,
        resetSettingsToDefaults,

        // SSE Actions
        connectSSE,
    }
})
