/**
 * ANSI Escape Code Parser
 * Converts ANSI escape sequences to HTML with CSS classes
 */

// ANSI code to CSS class/HTML mapping
const ANSI_CODES: Record<string, string> = {
  // Reset
  '0': '</span>',
  // Styles
  '1': '<span class="ansi-bold">',
  '2': '<span class="ansi-dim">',
  '3': '<span class="ansi-italic">',
  '4': '<span class="ansi-underline">',
  // Foreground colors (standard)
  '30': '<span class="ansi-black">',
  '31': '<span class="ansi-red">',
  '32': '<span class="ansi-green">',
  '33': '<span class="ansi-yellow">',
  '34': '<span class="ansi-blue">',
  '35': '<span class="ansi-magenta">',
  '36': '<span class="ansi-cyan">',
  '37': '<span class="ansi-white">',
  // Bright foreground
  '90': '<span class="ansi-bright-black">',
  '91': '<span class="ansi-bright-red">',
  '92': '<span class="ansi-bright-green">',
  '93': '<span class="ansi-bright-yellow">',
  '94': '<span class="ansi-bright-blue">',
  '95': '<span class="ansi-bright-magenta">',
  '96': '<span class="ansi-bright-cyan">',
  '97': '<span class="ansi-bright-white">',
  // Background colors
  '40': '<span class="ansi-bg-black">',
  '41': '<span class="ansi-bg-red">',
  '42': '<span class="ansi-bg-green">',
  '43': '<span class="ansi-bg-yellow">',
  '44': '<span class="ansi-bg-blue">',
  '45': '<span class="ansi-bg-magenta">',
  '46': '<span class="ansi-bg-cyan">',
  '47': '<span class="ansi-bg-white">',
}

/**
 * Parse ANSI escape codes and convert to HTML with CSS classes
 */
export function parseAnsi(text: string): string {
  // Escape HTML first
  let html = text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')

  // Parse ANSI escape sequences: \x1b[...m
  html = html.replace(/\x1b\[([0-9;]+)m/g, (_, codes) => {
    const parts = codes.split(';')
    let result = ''
    for (const code of parts) {
      if (code === '0') {
        // Reset: close all open spans (simplified)
        result += '</span>'.repeat(10) // Max nesting depth
      } else if (ANSI_CODES[code]) {
        result += ANSI_CODES[code]
      }
    }
    return result
  })

  // Remove any remaining escape sequences
  html = html.replace(/\x1b\[[0-9;]*[a-zA-Z]/g, '')

  return html
}

/**
 * Strip ANSI escape codes from text (for plain text output)
 */
export function stripAnsi(text: string): string {
  return text.replace(/\x1b\[[0-9;]*[a-zA-Z]/g, '')
}

/**
 * Check if text contains ANSI escape codes
 */
export function hasAnsiCodes(text: string): boolean {
  return /\x1b\[[0-9;]*[a-zA-Z]/.test(text)
}

/**
 * CSS styles for ANSI color classes (to be included in components)
 * These are the GitHub dark theme inspired colors
 */
export const ANSI_CSS = `
/* ANSI styles */
.ansi-bold { font-weight: bold; }
.ansi-dim { opacity: 0.7; }
.ansi-italic { font-style: italic; }
.ansi-underline { text-decoration: underline; }

/* Standard colors */
.ansi-black { color: #484f58; }
.ansi-red { color: #f85149; }
.ansi-green { color: #7ee787; }
.ansi-yellow { color: #d29922; }
.ansi-blue { color: #58a6ff; }
.ansi-magenta { color: #bc8cff; }
.ansi-cyan { color: #39c5cf; }
.ansi-white { color: #c9d1d9; }

/* Bright colors */
.ansi-bright-black { color: #6e7681; }
.ansi-bright-red { color: #ff7b72; }
.ansi-bright-green { color: #aff5b4; }
.ansi-bright-yellow { color: #e3b341; }
.ansi-bright-blue { color: #79c0ff; }
.ansi-bright-magenta { color: #d2a8ff; }
.ansi-bright-cyan { color: #56d4dd; }
.ansi-bright-white { color: #f0f6fc; }

/* Background colors */
.ansi-bg-black { background: #484f58; }
.ansi-bg-red { background: #f85149; color: #0d1117; }
.ansi-bg-green { background: #7ee787; color: #0d1117; }
.ansi-bg-yellow { background: #d29922; color: #0d1117; }
.ansi-bg-blue { background: #58a6ff; color: #0d1117; }
.ansi-bg-magenta { background: #bc8cff; color: #0d1117; }
.ansi-bg-cyan { background: #39c5cf; color: #0d1117; }
.ansi-bg-white { background: #c9d1d9; color: #0d1117; }
`
