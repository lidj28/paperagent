import api from './client'

// ==================== Types ====================

export interface Skill {
  name: string
  description: string
  allowedTools: string[]
  license: string
  author: string
  version?: string
  references?: string[]
  scripts?: string[]
  enabled?: boolean
}

export interface AgentSkillMapping {
  agentId: string
  agentName: string
  role: string
  skills: string[]
}

// Static agent-skill mapping from CLAUDE.md
export const AGENT_SKILL_MAPPINGS: AgentSkillMapping[] = [
  {
    agentId: 'reader_main',
    agentName: 'Reader',
    role: 'Literature Agent',
    skills: ['literature-review'],
  },
  {
    agentId: 'analyst_main',
    agentName: 'Analyst',
    role: 'Technical Analyst',
    skills: ['statistical-analysis', 'transformers'],
  },
  {
    agentId: 'critic_main',
    agentName: 'Critic',
    role: 'Quality Reviewer',
    skills: ['peer-review'],
  },
  {
    agentId: 'evaluator_main',
    agentName: 'Evaluator',
    role: 'Final Scorer',
    skills: ['scholar-evaluation'],
  },
  {
    agentId: 'reporter_main',
    agentName: 'Reporter',
    role: 'Document Generator',
    skills: ['scientific-writing'],
  },
]

// ==================== API Functions ====================

/**
 * List all available skills
 * Note: This requires a backend endpoint that reads from .claude/skills/
 */
export async function listSkills(): Promise<{
  skills: Skill[]
}> {
  try {
    const response = await api.get('/skills')
    return response.data
  } catch {
    // Fallback to static skill list if backend doesn't have the endpoint yet
    return {
      skills: getStaticSkills(),
    }
  }
}

/**
 * Get skill details
 */
export async function getSkill(name: string): Promise<Skill | null> {
  try {
    const response = await api.get(`/skills/${name}`)
    return response.data
  } catch {
    // Fallback to static data
    return getStaticSkills().find(s => s.name === name) || null
  }
}

/**
 * Get agent-skill mappings
 */
export function getAgentSkillMappings(): AgentSkillMapping[] {
  return AGENT_SKILL_MAPPINGS
}

// ==================== Static Data (Fallback) ====================

/**
 * Returns static skill definitions based on .claude/skills/ content
 * Used as fallback when backend endpoint is not available
 */
function getStaticSkills(): Skill[] {
  return [
    {
      name: 'literature-review',
      description: 'Conduct comprehensive, systematic literature reviews using multiple academic databases (PubMed, arXiv, bioRxiv, Semantic Scholar). Creates professionally formatted markdown documents and PDFs with verified citations.',
      allowedTools: ['Read', 'Write', 'Edit', 'Bash'],
      license: 'MIT',
      author: 'K-Dense Inc.',
      references: ['PRISMA guidelines', 'Cochrane Handbook'],
    },
    {
      name: 'peer-review',
      description: 'Structured manuscript/grant review with checklist-based evaluation. Methodology assessment, statistical validity, reporting standards compliance (CONSORT/STROBE), and constructive feedback.',
      allowedTools: ['Read', 'Write', 'Edit'],
      license: 'Apache-2.0',
      author: 'K-Dense Inc.',
    },
    {
      name: 'scholar-evaluation',
      description: 'Systematically evaluate scholarly work using the ScholarEval framework, providing structured assessment across research quality dimensions with quantitative scoring and actionable feedback.',
      allowedTools: ['Read', 'Write', 'Edit'],
      license: 'MIT',
      author: 'K-Dense Inc.',
    },
    {
      name: 'statistical-analysis',
      description: 'Guided statistical analysis with test selection and reporting. Help choosing appropriate tests, assumption checking, power analysis, and APA-formatted results.',
      allowedTools: ['Read', 'Write', 'Edit', 'Bash'],
      license: 'MIT',
      author: 'K-Dense Inc.',
    },
    {
      name: 'scientific-writing',
      description: 'Write scientific manuscripts in full paragraphs. IMRAD structure, citations (APA/AMA/Vancouver), figures/tables, reporting guidelines (CONSORT/STROBE/PRISMA) for research papers and journal submissions.',
      allowedTools: ['Read', 'Write', 'Edit'],
      license: 'MIT',
      author: 'K-Dense Inc.',
    },
    {
      name: 'transformers',
      description: 'Work with pre-trained transformer models for NLP, computer vision, audio, or multimodal tasks. Text generation, classification, QA, translation, summarization, image classification, and fine-tuning.',
      allowedTools: ['Read', 'Write', 'Edit', 'Bash'],
      license: 'Apache-2.0',
      author: 'K-Dense Inc.',
    },
  ]
}
