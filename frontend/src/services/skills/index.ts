/**
 * Skill/Plugin Service
 *
 * Manages agent skills and plugins with YAML frontmatter parsing.
 * Based on Cherry-Studio's PluginService pattern.
 */

// ==================== Types ====================

export type SkillType = 'agent' | 'command' | 'prompt'

export interface Skill {
  id: string
  name: string
  type: SkillType
  description: string
  version: string
  author?: string
  content: string
  enabled: boolean
  installed: boolean
  hash: string
  createdAt: string
  updatedAt: string
}

export interface SkillFrontmatter {
  name: string
  type: SkillType
  description: string
  version: string
  author?: string
  tags?: string[]
  model?: string
  temperature?: number
}

// ==================== Frontmatter Parser ====================

/**
 * Parse YAML frontmatter from skill content
 */
export function parseSkillFrontmatter(content: string): { frontmatter: SkillFrontmatter; body: string } | null {
  const match = content.match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/)
  if (!match) return null

  const [, yamlContent, body] = match

  try {
    // Simple YAML parsing (for production, use a proper YAML library)
    const frontmatter: Record<string, any> = {}
    const lines = yamlContent.split('\n')

    for (const line of lines) {
      const colonIndex = line.indexOf(':')
      if (colonIndex === -1) continue

      const key = line.slice(0, colonIndex).trim()
      let value: any = line.slice(colonIndex + 1).trim()

      // Handle arrays
      if (value.startsWith('[') && value.endsWith(']')) {
        value = value.slice(1, -1).split(',').map((s: string) => s.trim().replace(/['"]/g, ''))
      }
      // Handle numbers
      else if (!isNaN(Number(value))) {
        value = Number(value)
      }
      // Handle strings
      else {
        value = value.replace(/^['"]|['"]$/g, '')
      }

      frontmatter[key] = value
    }

    return {
      frontmatter: frontmatter as SkillFrontmatter,
      body: body.trim(),
    }
  } catch {
    return null
  }
}

/**
 * Generate content hash for change detection
 */
export function generateSkillHash(content: string): string {
  let hash = 0
  for (let i = 0; i < content.length; i++) {
    const char = content.charCodeAt(i)
    hash = ((hash << 5) - hash) + char
    hash = hash & hash
  }
  return Math.abs(hash).toString(36)
}

// ==================== Skill Service ====================

class SkillService {
  private skills: Map<string, Skill> = new Map()
  private apiBase = '/api/skills'

  /**
   * List all skills
   */
  async listSkills(): Promise<Skill[]> {
    const response = await fetch(this.apiBase)
    if (!response.ok) throw new Error('Failed to list skills')
    const skills = await response.json()
    skills.forEach((s: Skill) => this.skills.set(s.id, s))
    return skills
  }

  /**
   * Install a skill from content
   */
  async installSkill(content: string): Promise<Skill> {
    const parsed = parseSkillFrontmatter(content)
    if (!parsed) throw new Error('Invalid skill format')

    const response = await fetch(this.apiBase, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ...parsed.frontmatter,
        content: parsed.body,
        hash: generateSkillHash(content),
      }),
    })

    if (!response.ok) throw new Error('Failed to install skill')
    const skill = await response.json()
    this.skills.set(skill.id, skill)
    return skill
  }

  /**
   * Uninstall a skill
   */
  async uninstallSkill(id: string): Promise<void> {
    const response = await fetch(`${this.apiBase}/${id}`, {
      method: 'DELETE',
    })
    if (!response.ok) throw new Error('Failed to uninstall skill')
    this.skills.delete(id)
  }

  /**
   * Enable/disable a skill
   */
  async toggleSkill(id: string, enabled: boolean): Promise<Skill> {
    const response = await fetch(`${this.apiBase}/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled }),
    })
    if (!response.ok) throw new Error('Failed to toggle skill')
    const skill = await response.json()
    this.skills.set(id, skill)
    return skill
  }

  /**
   * Get enabled skills by type
   */
  getEnabledSkills(type?: SkillType): Skill[] {
    return Array.from(this.skills.values())
      .filter(s => s.enabled && s.installed && (!type || s.type === type))
  }

  /**
   * Check if skill needs update
   */
  needsUpdate(skill: Skill, newContent: string): boolean {
    return skill.hash !== generateSkillHash(newContent)
  }
}

export const skillService = new SkillService()
