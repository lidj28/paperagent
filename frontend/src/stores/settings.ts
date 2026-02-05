/**
 * Settings Store
 * User preferences for UI, code rendering, and behavior
 * 对标 Cherry-Studio settings store
 */
import { defineStore } from 'pinia'
import { ref, computed, watch } from 'vue'

// Syntax highlighting themes
export type SyntaxTheme =
  | 'one-dark'      // One Dark Pro (default dark)
  | 'one-light'     // One Light (default light)
  | 'github-dark'   // GitHub Dark
  | 'github-light'  // GitHub Light
  | 'monokai'       // Monokai
  | 'dracula'       // Dracula
  | 'nord'          // Nord
  | 'solarized-dark'  // Solarized Dark
  | 'solarized-light' // Solarized Light

export interface SyntaxThemeConfig {
  id: SyntaxTheme
  name: string
  isDark: boolean
}

export const SYNTAX_THEMES: SyntaxThemeConfig[] = [
  { id: 'one-dark', name: 'One Dark Pro', isDark: true },
  { id: 'one-light', name: 'One Light', isDark: false },
  { id: 'github-dark', name: 'GitHub Dark', isDark: true },
  { id: 'github-light', name: 'GitHub Light', isDark: false },
  { id: 'monokai', name: 'Monokai', isDark: true },
  { id: 'dracula', name: 'Dracula', isDark: true },
  { id: 'nord', name: 'Nord', isDark: true },
  { id: 'solarized-dark', name: 'Solarized Dark', isDark: true },
  { id: 'solarized-light', name: 'Solarized Light', isDark: false },
]

// Code block settings
export interface CodeBlockSettings {
  showLineNumbers: boolean
  collapseThreshold: number
  collapsedLines: number
  syntaxTheme: SyntaxTheme
  autoSyntaxTheme: boolean // Auto-switch based on app theme
  fontSize: number
  tabSize: number
  wordWrap: boolean
}

// Message display settings
export interface MessageSettings {
  showTimestamps: boolean
  showAvatars: boolean
  compactMode: boolean
  maxCollapsedLines: number
}

// Export settings
export interface ExportSettings {
  defaultFormat: 'markdown' | 'html' | 'json' | 'txt'
  includeTimestamps: boolean
  includeMetadata: boolean
  includeThinking: boolean
  includeToolCalls: boolean
  citationMode: 'keep' | 'remove' | 'footnote'
}

// MCP settings
export type MCPMode = 'off' | 'auto' | 'manual'

export interface MCPSettings {
  mode: MCPMode
  selectedServers: string[]
}

const STORAGE_KEY = 'paperagent-settings'

export const useSettingsStore = defineStore('settings', () => {
  // Code block settings
  const codeBlock = ref<CodeBlockSettings>({
    showLineNumbers: true,
    collapseThreshold: 30,
    collapsedLines: 10,
    syntaxTheme: 'one-dark',
    autoSyntaxTheme: true,
    fontSize: 13,
    tabSize: 2,
    wordWrap: false,
  })

  // Message settings
  const message = ref<MessageSettings>({
    showTimestamps: false,
    showAvatars: true,
    compactMode: false,
    maxCollapsedLines: 50,
  })

  // Export settings
  const exportSettings = ref<ExportSettings>({
    defaultFormat: 'markdown',
    includeTimestamps: true,
    includeMetadata: false,
    includeThinking: true,
    includeToolCalls: true,
    citationMode: 'keep',
  })

  // MCP settings (persisted per-browser)
  const mcpSettings = ref<MCPSettings>({
    mode: 'off',
    selectedServers: [],
  })

  // App theme (dark/light)
  const appTheme = ref<'dark' | 'light'>('dark')

  // Computed: effective syntax theme (considering auto mode)
  const effectiveSyntaxTheme = computed<SyntaxTheme>(() => {
    if (!codeBlock.value.autoSyntaxTheme) {
      return codeBlock.value.syntaxTheme
    }
    // Auto-select based on app theme
    const isDark = appTheme.value === 'dark'
    const currentTheme = SYNTAX_THEMES.find(t => t.id === codeBlock.value.syntaxTheme)
    if (currentTheme && currentTheme.isDark === isDark) {
      return codeBlock.value.syntaxTheme
    }
    // Switch to matching theme
    return isDark ? 'one-dark' : 'one-light'
  })

  // Get theme config
  function getThemeConfig(themeId: SyntaxTheme): SyntaxThemeConfig | undefined {
    return SYNTAX_THEMES.find(t => t.id === themeId)
  }

  // Get themes by type
  const darkThemes = computed(() => SYNTAX_THEMES.filter(t => t.isDark))
  const lightThemes = computed(() => SYNTAX_THEMES.filter(t => !t.isDark))

  // Update code block settings
  function updateCodeBlock(updates: Partial<CodeBlockSettings>) {
    codeBlock.value = { ...codeBlock.value, ...updates }
  }

  // Update message settings
  function updateMessage(updates: Partial<MessageSettings>) {
    message.value = { ...message.value, ...updates }
  }

  // Update export settings
  function updateExport(updates: Partial<ExportSettings>) {
    exportSettings.value = { ...exportSettings.value, ...updates }
  }

  // Update MCP settings
  function updateMcpSettings(updates: Partial<MCPSettings>) {
    mcpSettings.value = { ...mcpSettings.value, ...updates }
  }

  // Set MCP mode
  function setMcpMode(mode: MCPMode) {
    mcpSettings.value.mode = mode
  }

  // Set selected MCP servers
  function setSelectedMcpServers(servers: string[]) {
    mcpSettings.value.selectedServers = servers
  }

  // Set app theme
  function setAppTheme(theme: 'dark' | 'light') {
    appTheme.value = theme
  }

  // Set syntax theme
  function setSyntaxTheme(theme: SyntaxTheme) {
    codeBlock.value.syntaxTheme = theme
  }

  // Toggle auto syntax theme
  function toggleAutoSyntaxTheme() {
    codeBlock.value.autoSyntaxTheme = !codeBlock.value.autoSyntaxTheme
  }

  // Load from localStorage
  function loadSettings() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY)
      if (saved) {
        const parsed = JSON.parse(saved)
        if (parsed.codeBlock) codeBlock.value = { ...codeBlock.value, ...parsed.codeBlock }
        if (parsed.message) message.value = { ...message.value, ...parsed.message }
        if (parsed.exportSettings) exportSettings.value = { ...exportSettings.value, ...parsed.exportSettings }
        if (parsed.mcpSettings) mcpSettings.value = { ...mcpSettings.value, ...parsed.mcpSettings }
        if (parsed.appTheme) appTheme.value = parsed.appTheme
      }
      // Sync with document theme
      const docTheme = document.documentElement.getAttribute('data-theme')
      if (docTheme === 'light' || docTheme === 'dark') {
        appTheme.value = docTheme
      }
    } catch (err) {
      console.error('Failed to load settings:', err)
    }
  }

  // Save to localStorage
  function saveSettings() {
    try {
      const data = {
        codeBlock: codeBlock.value,
        message: message.value,
        exportSettings: exportSettings.value,
        mcpSettings: mcpSettings.value,
        appTheme: appTheme.value,
      }
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data))
    } catch (err) {
      console.error('Failed to save settings:', err)
    }
  }

  // Reset to defaults
  function resetSettings() {
    codeBlock.value = {
      showLineNumbers: true,
      collapseThreshold: 30,
      collapsedLines: 10,
      syntaxTheme: 'one-dark',
      autoSyntaxTheme: true,
      fontSize: 13,
      tabSize: 2,
      wordWrap: false,
    }
    message.value = {
      showTimestamps: false,
      showAvatars: true,
      compactMode: false,
      maxCollapsedLines: 50,
    }
    exportSettings.value = {
      defaultFormat: 'markdown',
      includeTimestamps: true,
      includeMetadata: false,
      includeThinking: true,
      includeToolCalls: true,
      citationMode: 'keep',
    }
    saveSettings()
  }

  // Auto-save on changes
  watch([codeBlock, message, exportSettings, mcpSettings, appTheme], () => {
    saveSettings()
  }, { deep: true })

  // Initialize
  loadSettings()

  return {
    // State
    codeBlock,
    message,
    exportSettings,
    mcpSettings,
    appTheme,

    // Computed
    effectiveSyntaxTheme,
    darkThemes,
    lightThemes,

    // Actions
    updateCodeBlock,
    updateMessage,
    updateExport,
    updateMcpSettings,
    setMcpMode,
    setSelectedMcpServers,
    setAppTheme,
    setSyntaxTheme,
    toggleAutoSyntaxTheme,
    getThemeConfig,
    loadSettings,
    saveSettings,
    resetSettings,
  }
})
