/**
 * useSkillCommand — 输入栏的 `/技能名` 命令
 *
 * 语义：命令只是"把技能目录收窄到用户点名的那几个"，和工具栏
 * SkillsButton 的 manual 档走的是同一条后端契约（skillNames）。
 * 不往提示词里塞任何"请使用 XX 技能"之类的指令 —— 目录里只剩这
 * 一个技能时，模型自然会去 load_skill（已实测），这符合 CLAUDE.md
 * 「不要写死提示词，让 agent 有需要时自行调用」。
 *
 * 输入形态：消息**开头**连续的若干个 `/技能名`，例如
 *   `/literature-review 帮我看看这篇综述的检索策略`
 *   `/peer-review /scientific-writing 逐段过一遍`
 * 发送时这些 token 会从正文里剥掉，只留下真正的问题。
 * 非开头位置的斜杠（URL、路径、日期）一律不受影响。
 */
import { ref, computed } from 'vue'
import { listRegistrySkills, type RegistrySkill } from '@/api/skills'

/** 消息开头的一串 `/skill-name`（技能名限定为字母数字与连字符） */
const LEADING_COMMANDS = /^(?:\/([A-Za-z0-9][A-Za-z0-9-]*)\s+)*/
/** 正在输入中的最后一个命令 token（光标处于末尾时才触发补全面板） */
const TRAILING_QUERY = /(?:^|\s)\/([A-Za-z0-9-]*)$/

/** 从原始输入里剥出命令与正文 */
export function parseSkillCommand(raw: string): { message: string; skillNames: string[] } {
  const names: string[] = []
  let rest = raw.replace(/^\s+/, '')
  // 逐个吃掉开头的 `/name `，遇到第一个非命令 token 就停
  for (;;) {
    const m = rest.match(/^\/([A-Za-z0-9][A-Za-z0-9-]*)(\s+|$)/)
    if (!m) break
    names.push(m[1])
    rest = rest.slice(m[0].length)
  }
  return { message: rest, skillNames: names }
}

export function useSkillCommand() {
  const skills = ref<RegistrySkill[]>([])
  const loaded = ref(false)
  const query = ref<string | null>(null) // null = 面板关闭
  const activeIndex = ref(0)

  async function loadSkills() {
    if (loaded.value) return
    loaded.value = true
    try {
      const res = await listRegistrySkills()
      if (res.success) skills.value = res.skills.filter(s => s.enabled !== false)
    } catch (e) {
      console.warn('[useSkillCommand] 加载技能列表失败', e)
      loaded.value = false
    }
  }

  const matches = computed(() => {
    if (query.value === null) return []
    const q = query.value.toLowerCase()
    return skills.value.filter(
      s => !q || s.name.toLowerCase().includes(q) || (s.description || '').toLowerCase().includes(q)
    )
  })

  const open = computed(() => query.value !== null && matches.value.length > 0)

  function close() {
    query.value = null
    activeIndex.value = 0
  }

  /**
   * 输入变化时调用。只有当光标在文本末尾、且末尾是一个未完成的
   * `/xxx` token 时才开面板 —— 避免在句中打斜杠时弹出来碍事。
   */
  function onInput(text: string, caret?: number) {
    if (caret !== undefined && caret !== text.length) return close()
    const m = text.match(TRAILING_QUERY)
    if (!m) return close()
    // 只认"开头那段命令区"里的斜杠：前面若已有正文则不触发
    const before = text.slice(0, text.length - m[0].length)
    if (before.replace(LEADING_COMMANDS, '').trim() !== '') return close()
    loadSkills()
    if (query.value !== m[1]) activeIndex.value = 0
    query.value = m[1]
  }

  /** 把面板里选中的技能名补全进输入框，返回新文本 */
  function applySkill(text: string, name: string): string {
    return text.replace(TRAILING_QUERY, (full) => `${full.startsWith(' ') ? ' ' : ''}/${name} `)
  }

  /**
   * 键盘导航。返回 true 表示事件已被面板消费，宿主不要再当作发送处理。
   * 宿主需在 ChatInputbar 的 @keydown 里最先调用它。
   */
  function onKeydown(e: KeyboardEvent, onPick: (name: string) => void): boolean {
    if (!open.value) return false
    const list = matches.value
    switch (e.key) {
      case 'ArrowDown':
        e.preventDefault()
        activeIndex.value = (activeIndex.value + 1) % list.length
        return true
      case 'ArrowUp':
        e.preventDefault()
        activeIndex.value = (activeIndex.value - 1 + list.length) % list.length
        return true
      case 'Enter':
      case 'Tab':
        if (e.isComposing) return false
        e.preventDefault()
        onPick(list[Math.min(activeIndex.value, list.length - 1)].name)
        return true
      case 'Escape':
        e.preventDefault()
        close()
        return true
      default:
        return false
    }
  }

  return { skills, matches, open, query, activeIndex, loadSkills, onInput, onKeydown, applySkill, close }
}
