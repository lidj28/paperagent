import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

export type MCPMode = 'off' | 'auto' | 'manual'
interface MCPSettings {
  mode: MCPMode
  selectedServers: string[]
}

const STORAGE_KEY = 'paperagent-settings'

function readSettings() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}')
    if (saved && typeof saved === 'object' && !Array.isArray(saved)) return saved
  } catch (err) {
    console.error('Failed to load settings:', err)
  }
  return {}
}

// Existing code blocks may have a saved highlighting theme.
function syntaxTheme(saved: ReturnType<typeof readSettings>): string {
  const current = saved.codeBlock?.syntaxTheme
  const dark = ['one-dark', 'github-dark', 'monokai', 'dracula', 'nord', 'solarized-dark']
  const light = ['one-light', 'github-light', 'solarized-light']
  const theme = document.documentElement.getAttribute('data-theme') || saved.appTheme
  const choices = theme === 'light' ? light : dark
  if (saved.codeBlock?.autoSyntaxTheme === false && [...dark, ...light].includes(current)) return current
  return choices.includes(current) ? current : choices[0]
}

export const useSettingsStore = defineStore('settings', () => {
  const saved = readSettings()
  const effectiveSyntaxTheme = syntaxTheme(saved)
  const mcpSettings = ref<MCPSettings>({
    mode: ['auto', 'manual'].includes(saved.mcpSettings?.mode) ? saved.mcpSettings.mode : 'off',
    selectedServers: Array.isArray(saved.mcpSettings?.selectedServers)
      ? saved.mcpSettings.selectedServers.filter((value: unknown) => typeof value === 'string')
      : [],
  })

  function setMcpMode(mode: MCPMode) {
    mcpSettings.value.mode = mode
  }

  function setSelectedMcpServers(servers: string[]) {
    mcpSettings.value.selectedServers = servers
  }

  watch(mcpSettings, value => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...readSettings(), mcpSettings: value }))
    } catch (err) {
      console.error('Failed to save settings:', err)
    }
  }, { deep: true })

  return { effectiveSyntaxTheme, mcpSettings, setMcpMode, setSelectedMcpServers }
})
