/**
 * Slash Commands System
 *
 * Provides slash command functionality for the chat input.
 * Based on Cherry-Studio's slash commands implementation.
 */

import { ref, computed } from 'vue'

// ==================== Types ====================

export interface SlashCommand {
  /** Command name (without /) */
  name: string
  /** Display label */
  label: string
  /** Description */
  description: string
  /** Icon name (Material Symbols) */
  icon?: string
  /** Command category */
  category?: 'system' | 'agent' | 'custom'
  /** Handler function */
  handler: (args: string, context: SlashCommandContext) => void | Promise<void>
  /** Whether command is enabled */
  enabled?: boolean
  /** Aliases for the command */
  aliases?: string[]
}

export interface SlashCommandContext {
  /** Current input text */
  inputText: string
  /** Set input text */
  setInputText: (text: string) => void
  /** Send message */
  sendMessage: (text: string) => void
  /** Clear chat */
  clearChat: () => void
  /** Current session ID */
  sessionId?: string
  /** Additional context data */
  data?: Record<string, unknown>
}

export interface SlashCommandMatch {
  command: SlashCommand
  args: string
  startIndex: number
  endIndex: number
}

// ==================== Built-in Commands ====================

export const BUILT_IN_COMMANDS: SlashCommand[] = [
  {
    name: 'clear',
    label: '清空对话',
    description: '清空当前对话历史',
    icon: 'delete_sweep',
    category: 'system',
    handler: (_, ctx) => ctx.clearChat(),
    aliases: ['cls'],
  },
  {
    name: 'new',
    label: '新建对话',
    description: '开始一个新的对话',
    icon: 'add_circle',
    category: 'system',
    handler: (_, ctx) => {
      ctx.clearChat()
      ctx.setInputText('')
    },
  },
  {
    name: 'help',
    label: '帮助',
    description: '显示可用的斜杠命令',
    icon: 'help',
    category: 'system',
    handler: (_, ctx) => {
      ctx.sendMessage('/help')
    },
  },
  {
    name: 'model',
    label: '切换模型',
    description: '切换当前使用的模型',
    icon: 'smart_toy',
    category: 'system',
    handler: () => {
      // Emit event to open model selector
      window.dispatchEvent(new CustomEvent('open-model-selector'))
    },
  },
  {
    name: 'settings',
    label: '设置',
    description: '打开设置页面',
    icon: 'settings',
    category: 'system',
    handler: () => {
      window.dispatchEvent(new CustomEvent('open-settings'))
    },
  },
  {
    name: 'export',
    label: '导出对话',
    description: '导出当前对话为 Markdown',
    icon: 'download',
    category: 'system',
    handler: () => {
      window.dispatchEvent(new CustomEvent('export-chat'))
    },
  },
  {
    name: 'search',
    label: '搜索',
    description: '搜索对话历史',
    icon: 'search',
    category: 'system',
    handler: () => {
      window.dispatchEvent(new CustomEvent('open-search'))
    },
  },
]

// ==================== Slash Command Manager ====================

class SlashCommandManager {
  private commands: Map<string, SlashCommand> = new Map()
  private aliasMap: Map<string, string> = new Map()

  constructor() {
    // Register built-in commands
    BUILT_IN_COMMANDS.forEach(cmd => this.register(cmd))
  }

  /**
   * Register a slash command
   */
  register(command: SlashCommand): void {
    this.commands.set(command.name.toLowerCase(), command)

    // Register aliases
    if (command.aliases) {
      command.aliases.forEach(alias => {
        this.aliasMap.set(alias.toLowerCase(), command.name.toLowerCase())
      })
    }
  }

  /**
   * Unregister a slash command
   */
  unregister(name: string): void {
    const cmd = this.commands.get(name.toLowerCase())
    if (cmd) {
      this.commands.delete(name.toLowerCase())
      // Remove aliases
      if (cmd.aliases) {
        cmd.aliases.forEach(alias => {
          this.aliasMap.delete(alias.toLowerCase())
        })
      }
    }
  }

  /**
   * Get a command by name or alias
   */
  get(name: string): SlashCommand | undefined {
    const normalizedName = name.toLowerCase()
    // Check direct name
    if (this.commands.has(normalizedName)) {
      return this.commands.get(normalizedName)
    }
    // Check alias
    const aliasTarget = this.aliasMap.get(normalizedName)
    if (aliasTarget) {
      return this.commands.get(aliasTarget)
    }
    return undefined
  }

  /**
   * Get all registered commands
   */
  getAll(): SlashCommand[] {
    return Array.from(this.commands.values())
  }

  /**
   * Get commands by category
   */
  getByCategory(category: SlashCommand['category']): SlashCommand[] {
    return this.getAll().filter(cmd => cmd.category === category)
  }

  /**
   * Search commands by query
   */
  search(query: string): SlashCommand[] {
    const q = query.toLowerCase()
    return this.getAll().filter(cmd =>
      cmd.name.toLowerCase().includes(q) ||
      cmd.label.toLowerCase().includes(q) ||
      cmd.description.toLowerCase().includes(q) ||
      cmd.aliases?.some(a => a.toLowerCase().includes(q))
    )
  }

  /**
   * Parse input text for slash command
   */
  parse(text: string): SlashCommandMatch | null {
    const trimmed = text.trim()
    if (!trimmed.startsWith('/')) return null

    // Extract command and args
    const match = trimmed.match(/^\/(\w+)(?:\s+(.*))?$/)
    if (!match) return null

    const [fullMatch, cmdName, args = ''] = match
    const command = this.get(cmdName)

    if (!command) return null

    return {
      command,
      args: args.trim(),
      startIndex: 0,
      endIndex: fullMatch.length,
    }
  }

  /**
   * Execute a slash command
   */
  async execute(text: string, context: SlashCommandContext): Promise<boolean> {
    const match = this.parse(text)
    if (!match) return false

    if (match.command.enabled === false) {
      console.warn(`Command /${match.command.name} is disabled`)
      return false
    }

    try {
      await match.command.handler(match.args, context)
      return true
    } catch (error) {
      console.error(`Error executing command /${match.command.name}:`, error)
      return false
    }
  }
}

// ==================== Singleton Instance ====================

export const slashCommands = new SlashCommandManager()

// ==================== Vue Composable ====================

/**
 * Composable for slash command functionality
 */
export function useSlashCommands() {
  const showSuggestions = ref(false)
  const suggestions = ref<SlashCommand[]>([])
  const selectedIndex = ref(0)

  /**
   * Update suggestions based on input
   */
  function updateSuggestions(input: string): void {
    if (!input.startsWith('/')) {
      showSuggestions.value = false
      suggestions.value = []
      return
    }

    const query = input.slice(1) // Remove leading /
    if (query === '') {
      // Show all commands
      suggestions.value = slashCommands.getAll()
    } else {
      // Search commands
      suggestions.value = slashCommands.search(query)
    }

    showSuggestions.value = suggestions.value.length > 0
    selectedIndex.value = 0
  }

  /**
   * Select next suggestion
   */
  function selectNext(): void {
    if (suggestions.value.length === 0) return
    selectedIndex.value = (selectedIndex.value + 1) % suggestions.value.length
  }

  /**
   * Select previous suggestion
   */
  function selectPrevious(): void {
    if (suggestions.value.length === 0) return
    selectedIndex.value = (selectedIndex.value - 1 + suggestions.value.length) % suggestions.value.length
  }

  /**
   * Get currently selected command
   */
  const selectedCommand = computed(() => {
    return suggestions.value[selectedIndex.value]
  })

  /**
   * Hide suggestions
   */
  function hideSuggestions(): void {
    showSuggestions.value = false
    suggestions.value = []
    selectedIndex.value = 0
  }

  return {
    showSuggestions,
    suggestions,
    selectedIndex,
    selectedCommand,
    updateSuggestions,
    selectNext,
    selectPrevious,
    hideSuggestions,
    execute: slashCommands.execute.bind(slashCommands),
    register: slashCommands.register.bind(slashCommands),
    unregister: slashCommands.unregister.bind(slashCommands),
  }
}
