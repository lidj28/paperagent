/**
 * Tool Executor Service
 *
 * Handles tool call execution with approval workflow.
 * Based on Cherry-Studio's ToolExecutor pattern.
 */

import type { Tool, ToolCall } from '@/types/tool'

// ==================== Types ====================

export type ToolApprovalStatus = 'pending' | 'approved' | 'rejected' | 'auto_approved'

export interface ToolExecutionRequest {
  toolCall: ToolCall
  tool: Tool
  sessionId: string
  messageId: string
}

export interface ToolExecutionResult {
  toolCallId: string
  status: 'success' | 'error' | 'cancelled'
  result?: unknown
  error?: string
  duration: number
}

export interface ToolApprovalRequest {
  toolCall: ToolCall
  tool: Tool
  resolve: (approved: boolean) => void
}

// ==================== Tool Executor ====================

export class ToolExecutor {
  private pendingApprovals: Map<string, ToolApprovalRequest> = new Map()
  private autoApprovePatterns: Set<string> = new Set()

  /**
   * Execute a tool call
   */
  async execute(request: ToolExecutionRequest): Promise<ToolExecutionResult> {
    const startTime = Date.now()
    const { toolCall, tool } = request

    try {
      // Check if auto-approved
      const needsApproval = !this.isAutoApproved(tool)

      if (needsApproval) {
        const approved = await this.requestApproval(toolCall, tool)
        if (!approved) {
          return {
            toolCallId: toolCall.id,
            status: 'cancelled',
            error: 'Tool execution rejected by user',
            duration: Date.now() - startTime,
          }
        }
      }

      // Execute the tool
      const result = await this.executeToolCall(toolCall, tool)

      return {
        toolCallId: toolCall.id,
        status: 'success',
        result,
        duration: Date.now() - startTime,
      }
    } catch (error: any) {
      return {
        toolCallId: toolCall.id,
        status: 'error',
        error: error.message || 'Tool execution failed',
        duration: Date.now() - startTime,
      }
    }
  }

  /**
   * Request user approval for tool execution
   */
  private requestApproval(toolCall: ToolCall, tool: Tool): Promise<boolean> {
    return new Promise((resolve) => {
      const request: ToolApprovalRequest = { toolCall, tool, resolve }
      this.pendingApprovals.set(toolCall.id, request)

      // Emit event for UI to show approval dialog
      window.dispatchEvent(new CustomEvent('tool-approval-request', {
        detail: { toolCallId: toolCall.id, toolName: tool.name, arguments: toolCall.arguments }
      }))
    })
  }

  /**
   * Approve a pending tool execution
   */
  approve(toolCallId: string): void {
    const request = this.pendingApprovals.get(toolCallId)
    if (request) {
      request.resolve(true)
      this.pendingApprovals.delete(toolCallId)
    }
  }

  /**
   * Reject a pending tool execution
   */
  reject(toolCallId: string): void {
    const request = this.pendingApprovals.get(toolCallId)
    if (request) {
      request.resolve(false)
      this.pendingApprovals.delete(toolCallId)
    }
  }

  /**
   * Check if tool is auto-approved
   */
  private isAutoApproved(tool: Tool): boolean {
    return this.autoApprovePatterns.has(tool.name) ||
           this.autoApprovePatterns.has('*')
  }

  /**
   * Set auto-approve patterns
   */
  setAutoApprove(patterns: string[]): void {
    this.autoApprovePatterns = new Set(patterns)
  }

  /**
   * Execute the actual tool call
   */
  private async executeToolCall(toolCall: ToolCall, tool: Tool): Promise<unknown> {
    // This would be implemented based on tool type (MCP, built-in, etc.)
    // For now, emit an event for external handling
    return new Promise((resolve, reject) => {
      const handler = (event: CustomEvent) => {
        window.removeEventListener('tool-result', handler as EventListener)
        if (event.detail.error) {
          reject(new Error(event.detail.error))
        } else {
          resolve(event.detail.result)
        }
      }

      window.addEventListener('tool-result', handler as EventListener)
      window.dispatchEvent(new CustomEvent('tool-execute', {
        detail: { toolCallId: toolCall.id, toolName: tool.name, arguments: toolCall.arguments }
      }))

      // Timeout after 60 seconds
      setTimeout(() => {
        window.removeEventListener('tool-result', handler as EventListener)
        reject(new Error('Tool execution timeout'))
      }, 60000)
    })
  }
}

export const toolExecutor = new ToolExecutor()
