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
    AddServerRequest,
    UpdateServerRequest,
    MCPSettings,
    MCPSettingsUpdate
} from '@/api/mcp'

export interface MCPState {
    servers: MCPServer[]
    tools: MCPTool[]
    settings: MCPSettings | null
    initialized: boolean
    loading: boolean
    error: string | null
}

// 默认设置
const DEFAULT_SETTINGS: MCPSettings = {
    defaultTimeout: 30,
    maxRetries: 3,
    retryDelay: 1000,
    trustMode: 'prompt',
    trustedServers: [],
    logLevel: 'info',
    maxLogEntries: 1000,
    persistLogs: false,
    maxConcurrentCalls: 5,
    cacheToolResults: true,
    cacheTTL: 300,
    autoStartEnabled: true,
    autoStartServers: [],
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

    const enabledServers = computed(() =>
        servers.value.filter(s => s.enabled)
    )

    const serverCount = computed(() => servers.value.length)
    const toolCount = computed(() => tools.value.length)

    const getServerByName = computed(() => (name: string) =>
        servers.value.find(s => s.name === name)
    )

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

            // Sync MCP tools to toolsStore for AI integration
            // Group tools by server and register them
            const toolsByServer = new Map<string, mcpApi.MCPTool[]>()
            for (const tool of result.tools) {
                const serverId = tool.server || 'unknown'
                if (!toolsByServer.has(serverId)) {
                    toolsByServer.set(serverId, [])
                }
                toolsByServer.get(serverId)!.push(tool)
            }

            // Register tools for each server
            const { useToolsStore } = await import('@/stores/tools')
            const toolsStore = useToolsStore()
            for (const [serverId, serverTools] of toolsByServer) {
                // Ensure server exists in toolsStore
                const existingServer = toolsStore.getMcpServer(serverId)
                if (!existingServer) {
                    const now = new Date().toISOString()
                    toolsStore.addMcpServer({
                        id: serverId,
                        name: serverId,
                        transport: 'stdio',
                        enabled: true,
                        status: 'running',
                        tools: [],
                        resources: [],
                        createdAt: now,
                        updatedAt: now,
                    })
                }
                // Convert api/mcp MCPTool to types/tool MCPTool format
                const convertedTools = serverTools.map(t => ({
                    name: t.name,
                    description: t.description,
                    inputSchema: t.inputSchema || { type: 'object', properties: {} },
                    serverId: serverId,
                }))
                toolsStore.registerMcpTools(serverId, convertedTools)
            }
        } catch (e) {
            console.error('[MCP Store] Refresh tools failed:', e)
        }
    }

    /**
     * Add a new MCP server
     */
    async function addServer(config: AddServerRequest): Promise<boolean> {
        try {
            await mcpApi.addServer(config)
            await initialize() // Refresh list
            return true
        } catch (e) {
            error.value = e instanceof Error ? e.message : String(e)
            return false
        }
    }

    /**
     * Update an existing server
     */
    async function updateServer(name: string, config: UpdateServerRequest): Promise<boolean> {
        try {
            await mcpApi.updateServer(name, config)
            await initialize()
            return true
        } catch (e) {
            error.value = e instanceof Error ? e.message : String(e)
            return false
        }
    }

    /**
     * Delete a server
     */
    async function deleteServer(name: string): Promise<boolean> {
        try {
            await mcpApi.deleteServer(name)
            await initialize()
            return true
        } catch (e) {
            error.value = e instanceof Error ? e.message : String(e)
            return false
        }
    }

    /**
     * Start a server
     */
    async function startServer(name: string): Promise<boolean> {
        try {
            await mcpApi.startServer(name)

            // Update local state
            const server = servers.value.find(s => s.name === name)
            if (server) {
                server.running = true
                server.error = undefined
            }

            // Refresh tools after starting
            await refreshTools()
            return true
        } catch (e) {
            const server = servers.value.find(s => s.name === name)
            if (server) {
                server.error = e instanceof Error ? e.message : String(e)
            }
            return false
        }
    }

    /**
     * Stop a server
     */
    async function stopServer(name: string): Promise<boolean> {
        try {
            await mcpApi.stopServer(name)

            // Update local state
            const server = servers.value.find(s => s.name === name)
            if (server) {
                server.running = false
            }

            // Refresh tools after stopping
            await refreshTools()
            return true
        } catch (e) {
            error.value = e instanceof Error ? e.message : String(e)
            return false
        }
    }

    /**
     * Restart a server
     */
    async function restartServer(name: string): Promise<boolean> {
        try {
            await mcpApi.restartServer(name)

            // Update local state
            const server = servers.value.find(s => s.name === name)
            if (server) {
                server.running = true
                server.error = undefined
            }

            await refreshTools()
            return true
        } catch (e) {
            const server = servers.value.find(s => s.name === name)
            if (server) {
                server.error = e instanceof Error ? e.message : String(e)
            }
            return false
        }
    }

    /**
     * Call an MCP tool
     */
    async function callTool(toolName: string, args: Record<string, unknown> = {}): Promise<unknown> {
        try {
            return await mcpApi.callTool(toolName, args)
        } catch (e) {
            error.value = e instanceof Error ? e.message : String(e)
            throw e
        }
    }

    /**
     * MCP tool executor for toolsStore integration
     * Signature matches toolsStore.setMCPExecutor requirements
     */
    async function mcpToolExecutor(
        _serverId: string,
        toolName: string,
        args: Record<string, unknown>
    ): Promise<unknown> {
        // The serverId is embedded in MCP tool names, we just use toolName directly
        return await callTool(toolName, args)
    }

    /**
     * Save configuration
     */
    async function saveConfig(): Promise<boolean> {
        try {
            await mcpApi.saveConfig()
            return true
        } catch (e) {
            error.value = e instanceof Error ? e.message : String(e)
            return false
        }
    }

    /**
     * Reload configuration
     */
    async function reloadConfig(): Promise<boolean> {
        try {
            const result = await mcpApi.reloadConfig()
            servers.value = result.servers
            await refreshTools()
            return true
        } catch (e) {
            error.value = e instanceof Error ? e.message : String(e)
            return false
        }
    }

    /**
     * Check server health
     */
    async function checkServerHealth(name: string): Promise<mcpApi.MCPHealthStatus | null> {
        try {
            return await mcpApi.checkServerHealth(name)
        } catch (e) {
            console.error(`[MCP Store] Health check failed for ${name}:`, e)
            return null
        }
    }

    /**
     * Get server logs
     */
    async function getServerLogs(
        name: string,
        options: { level?: string; limit?: number; since?: string } = {}
    ): Promise<mcpApi.MCPLogEntry[]> {
        try {
            const result = await mcpApi.getServerLogs(name, options)
            return result.logs
        } catch (e) {
            console.error(`[MCP Store] Get logs failed for ${name}:`, e)
            return []
        }
    }

    /**
     * Clear error state
     */
    function clearError(): void {
        error.value = null
    }

    // ==================== Settings Actions ====================

    /**
     * Load settings from backend
     */
    async function loadSettings(): Promise<MCPSettings> {
        try {
            const result = await mcpApi.getSettings()
            settings.value = result
            return result
        } catch (e) {
            console.error('[MCP Store] Load settings failed:', e)
            // Keep using current/default settings
            return settings.value
        }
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

    /**
     * Disconnect from SSE event stream
     */
    function disconnectSSE(): void {
        if (eventSource.value) {
            eventSource.value.close()
            eventSource.value = null
            sseConnected.value = false
            console.log('[MCP Store] SSE disconnected')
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
        enabledServers,
        serverCount,
        toolCount,
        getServerByName,
        getToolsByServer,

        // Actions
        initialize,
        refreshTools,
        addServer,
        updateServer,
        deleteServer,
        startServer,
        stopServer,
        restartServer,
        callTool,
        mcpToolExecutor,
        saveConfig,
        reloadConfig,
        checkServerHealth,
        getServerLogs,
        clearError,

        // Settings Actions
        loadSettings,
        saveSettings,
        resetSettingsToDefaults,

        // SSE Actions
        connectSSE,
        disconnectSSE,
    }
})
