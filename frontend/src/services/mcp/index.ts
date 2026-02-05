/**
 * MCP Service
 * High-level service layer for MCP operations
 * Provides abstraction over store and API with additional features
 */

import { ref, computed, watch } from 'vue'
import { useMcpStore } from '@/stores/mcp'
import * as mcpApi from '@/api/mcp'
import type {
    MCPServer,
    MCPTool,
    MCPSettings,
    MCPTask,
    ApprovalRequest,
    TelemetryStats,
} from '@/api/mcp'

// ==================== Types ====================

export interface MCPServiceOptions {
    autoRefresh?: boolean
    refreshInterval?: number  // ms
    onError?: (error: Error) => void
}

export interface ToolSearchResult {
    tool: MCPTool
    server: MCPServer | undefined
    score: number  // relevance score
}

export interface ServerHealthSummary {
    total: number
    running: number
    errored: number
    stopped: number
}

// ==================== MCPService Class ====================

export class MCPService {
    private store = useMcpStore()
    private options: MCPServiceOptions
    private refreshTimer: ReturnType<typeof setInterval> | null = null
    private eventListeners: Map<string, Set<Function>> = new Map()

    // Reactive state for additional features
    private _pendingApprovals = ref<ApprovalRequest[]>([])
    private _activeTasks = ref<MCPTask[]>([])
    private _telemetryStats = ref<TelemetryStats | null>(null)

    constructor(options: MCPServiceOptions = {}) {
        this.options = {
            autoRefresh: false,
            refreshInterval: 30000,
            ...options,
        }

        if (this.options.autoRefresh) {
            this.startAutoRefresh()
        }
    }

    // ==================== Getters ====================

    get servers() {
        return this.store.servers
    }

    get tools() {
        return this.store.tools
    }

    get settings() {
        return this.store.settings
    }

    get initialized() {
        return this.store.initialized
    }

    get loading() {
        return this.store.loading
    }

    get error() {
        return this.store.error
    }

    get pendingApprovals() {
        return this._pendingApprovals.value
    }

    get activeTasks() {
        return this._activeTasks.value
    }

    get telemetryStats() {
        return this._telemetryStats.value
    }

    // ==================== Computed Properties ====================

    get healthSummary(): ServerHealthSummary {
        const servers = this.store.servers
        return {
            total: servers.length,
            running: servers.filter(s => s.running).length,
            errored: servers.filter(s => s.error).length,
            stopped: servers.filter(s => !s.running && !s.error).length,
        }
    }

    get toolCount(): number {
        return this.store.tools.length
    }

    get hasPendingApprovals(): boolean {
        return this._pendingApprovals.value.length > 0
    }

    // ==================== Initialization ====================

    async initialize(): Promise<void> {
        await this.store.initialize()
        await this.store.loadSettings()
        this.emit('initialized')
    }

    // ==================== Server Operations ====================

    async startServer(name: string): Promise<boolean> {
        const result = await this.store.startServer(name)
        if (result) {
            this.emit('serverStarted', { name })
        }
        return result
    }

    async stopServer(name: string): Promise<boolean> {
        const result = await this.store.stopServer(name)
        if (result) {
            this.emit('serverStopped', { name })
        }
        return result
    }

    async restartServer(name: string): Promise<boolean> {
        const result = await this.store.restartServer(name)
        if (result) {
            this.emit('serverRestarted', { name })
        }
        return result
    }

    async addServer(config: mcpApi.AddServerRequest): Promise<boolean> {
        const result = await this.store.addServer(config)
        if (result) {
            this.emit('serverAdded', { name: config.name })
        }
        return result
    }

    async deleteServer(name: string): Promise<boolean> {
        const result = await this.store.deleteServer(name)
        if (result) {
            this.emit('serverDeleted', { name })
        }
        return result
    }

    getServer(name: string): MCPServer | undefined {
        return this.store.servers.find(s => s.name === name)
    }

    getServerTools(serverName: string): MCPTool[] {
        return this.store.tools.filter(t => t.server === serverName)
    }

    // ==================== Tool Operations ====================

    async callTool(toolName: string, args: Record<string, unknown> = {}): Promise<unknown> {
        const result = await this.store.callTool(toolName, args)
        this.emit('toolCalled', { toolName, args, result })
        return result
    }

    getTool(name: string): MCPTool | undefined {
        return this.store.tools.find(t => t.name === name)
    }

    /**
     * Search tools by query string
     * Matches against tool name and description
     */
    searchTools(query: string, options: { limit?: number; serverFilter?: string } = {}): ToolSearchResult[] {
        const { limit = 20, serverFilter } = options
        const queryLower = query.toLowerCase()

        let tools = this.store.tools
        if (serverFilter) {
            tools = tools.filter(t => t.server === serverFilter)
        }

        const results: ToolSearchResult[] = []

        for (const tool of tools) {
            let score = 0

            // Name match (higher priority)
            if (tool.name.toLowerCase().includes(queryLower)) {
                score += 10
                if (tool.name.toLowerCase().startsWith(queryLower)) {
                    score += 5
                }
            }

            // Description match
            if (tool.description?.toLowerCase().includes(queryLower)) {
                score += 3
            }

            if (score > 0) {
                const server = this.store.servers.find(s => s.name === tool.server)
                results.push({ tool, server, score })
            }
        }

        // Sort by score descending
        results.sort((a, b) => b.score - a.score)

        return results.slice(0, limit)
    }

    // ==================== Settings Operations ====================

    async loadSettings(): Promise<MCPSettings> {
        return await this.store.loadSettings()
    }

    async saveSettings(settings: Partial<MCPSettings>): Promise<boolean> {
        const result = await this.store.saveSettings(settings)
        if (result) {
            this.emit('settingsSaved', { settings })
        }
        return result
    }

    async resetSettings(): Promise<boolean> {
        return await this.store.resetSettingsToDefaults()
    }

    // ==================== Approval Operations ====================

    async refreshPendingApprovals(): Promise<void> {
        try {
            const result = await mcpApi.listPendingApprovals()
            this._pendingApprovals.value = result.requests
        } catch (e) {
            this.handleError(e as Error)
        }
    }

    async approveRequest(requestId: string): Promise<boolean> {
        try {
            await mcpApi.approveRequest(requestId)
            await this.refreshPendingApprovals()
            this.emit('approvalApproved', { requestId })
            return true
        } catch (e) {
            this.handleError(e as Error)
            return false
        }
    }

    async rejectRequest(requestId: string, reason?: string): Promise<boolean> {
        try {
            await mcpApi.rejectRequest(requestId, reason)
            await this.refreshPendingApprovals()
            this.emit('approvalRejected', { requestId, reason })
            return true
        } catch (e) {
            this.handleError(e as Error)
            return false
        }
    }

    // ==================== Task Operations ====================

    async refreshActiveTasks(): Promise<void> {
        try {
            const result = await mcpApi.listActiveTasks()
            this._activeTasks.value = result.tasks
        } catch (e) {
            this.handleError(e as Error)
        }
    }

    async cancelTask(taskId: string, reason?: string): Promise<boolean> {
        try {
            await mcpApi.cancelTask(taskId, reason)
            await this.refreshActiveTasks()
            this.emit('taskCancelled', { taskId, reason })
            return true
        } catch (e) {
            this.handleError(e as Error)
            return false
        }
    }

    async cancelAllTasks(reason?: string): Promise<number> {
        try {
            const result = await mcpApi.cancelAllTasks(reason)
            await this.refreshActiveTasks()
            this.emit('allTasksCancelled', { count: result.cancelled_count, reason })
            return result.cancelled_count
        } catch (e) {
            this.handleError(e as Error)
            return 0
        }
    }

    // ==================== Telemetry Operations ====================

    async refreshTelemetryStats(): Promise<void> {
        try {
            const stats = await mcpApi.getTelemetryStats()
            this._telemetryStats.value = stats
        } catch (e) {
            this.handleError(e as Error)
        }
    }

    // ==================== Auto-refresh ====================

    startAutoRefresh(): void {
        if (this.refreshTimer) return

        this.refreshTimer = setInterval(async () => {
            try {
                await this.store.initialize()
                await this.refreshPendingApprovals()
                await this.refreshActiveTasks()
            } catch (e) {
                this.handleError(e as Error)
            }
        }, this.options.refreshInterval)
    }

    stopAutoRefresh(): void {
        if (this.refreshTimer) {
            clearInterval(this.refreshTimer)
            this.refreshTimer = null
        }
    }

    // ==================== Event Handling ====================

    on(event: string, callback: Function): () => void {
        if (!this.eventListeners.has(event)) {
            this.eventListeners.set(event, new Set())
        }
        this.eventListeners.get(event)!.add(callback)

        // Return unsubscribe function
        return () => {
            this.eventListeners.get(event)?.delete(callback)
        }
    }

    off(event: string, callback: Function): void {
        this.eventListeners.get(event)?.delete(callback)
    }

    private emit(event: string, data?: unknown): void {
        const listeners = this.eventListeners.get(event)
        if (listeners) {
            for (const callback of listeners) {
                try {
                    callback(data)
                } catch (e) {
                    console.error(`Error in event listener for ${event}:`, e)
                }
            }
        }
    }

    // ==================== Error Handling ====================

    private handleError(error: Error): void {
        console.error('[MCPService]', error)
        if (this.options.onError) {
            this.options.onError(error)
        }
        this.emit('error', error)
    }

    // ==================== Cleanup ====================

    dispose(): void {
        this.stopAutoRefresh()
        this.eventListeners.clear()
    }
}

// ==================== Singleton Instance ====================

let serviceInstance: MCPService | null = null

export function useMCPService(options?: MCPServiceOptions): MCPService {
    if (!serviceInstance) {
        serviceInstance = new MCPService(options)
    }
    return serviceInstance
}

export function disposeMCPService(): void {
    if (serviceInstance) {
        serviceInstance.dispose()
        serviceInstance = null
    }
}

// ==================== Utility Functions ====================

/**
 * Format tool name for display
 * e.g., "mcp__filesystem__readFile" -> "readFile (filesystem)"
 */
export function formatToolName(toolName: string): string {
    const match = toolName.match(/^mcp__(.+?)__(.+)$/)
    if (match) {
        return `${match[2]} (${match[1]})`
    }
    return toolName
}

/**
 * Parse MCP tool name
 */
export function parseToolName(toolName: string): { server: string; tool: string } | null {
    const match = toolName.match(/^mcp__(.+?)__(.+)$/)
    if (match) {
        return { server: match[1], tool: match[2] }
    }
    return null
}

/**
 * Check if a tool name is an MCP tool
 */
export function isMCPTool(toolName: string): boolean {
    return toolName.startsWith('mcp__') && toolName.includes('__', 5)
}

// Export default
export default {
    MCPService,
    useMCPService,
    disposeMCPService,
    formatToolName,
    parseToolName,
    isMCPTool,
}
