/**
 * Skills API — .claude/skills/ 技能包（只读 registry）
 *
 * 技能只有这一种：磁盘上的技能包。模型通过 load_skill / read_skill_file
 * 渐进式加载，这里的接口让用户核对"模型到底看到了什么"。
 *
 * 旧的数据库侧 Skill（本质是助手预设）已并入「助手」，不再有 CRUD。
 */
import api from './client'

// ==================== Types ====================

/** .claude/skills/ 目录中的 registry skill */
export interface RegistrySkill {
  name: string
  description: string
  allowedTools: string[]
  license: string
  author: string
  version?: string
  references: string[]
  scripts: string[]
  assets: string[]
  /** 技能包目录（相对项目根） */
  path?: string
  enabled: boolean
}

/** 技能包详情：模型 load_skill 拿到的同一份正文 */
export interface RegistrySkillDetail extends RegistrySkill {
  /** SKILL.md 去掉 front-matter 的正文 */
  body: string
  /** references + scripts + assets 的相对路径清单 */
  resources: string[]
}

// ==================== Registry API (.claude/skills/) ====================

/**
 * 获取 .claude/skills/ 目录的技能列表（只读）
 */
export async function listRegistrySkills(): Promise<{ success: boolean; skills: RegistrySkill[] }> {
  const response = await api.get('/skills/registry')
  return response.data
}

/**
 * 重新加载 .claude/skills/ 技能
 */
export async function reloadRegistry(): Promise<{ success: boolean; count: number }> {
  const response = await api.post('/skills/registry/reload')
  return response.data
}

/**
 * 获取单个技能包详情（SKILL.md 正文 + 可读资源清单）
 *
 * 拿到的正文与模型 `load_skill(name)` 完全一致，用于核对"模型看到了什么"。
 */
export async function getRegistrySkill(
  name: string
): Promise<{ success: boolean; skill: RegistrySkillDetail }> {
  const response = await api.get(`/skills/registry/${encodeURIComponent(name)}`)
  return response.data
}

/**
 * 读取技能包内的一个文件（与 read_skill_file 工具共用同一套路径防护）
 */
export async function readRegistrySkillFile(
  name: string,
  path: string,
  offset = 0
): Promise<{
  success: boolean
  skill: string
  path: string
  content: string
  truncated: boolean
  next_offset: number | null
}> {
  const response = await api.get(`/skills/registry/${encodeURIComponent(name)}/file`, {
    params: { path, offset },
  })
  return response.data
}
