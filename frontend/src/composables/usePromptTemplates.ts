/**
 * usePromptTemplates - Composable for managing prompt templates
 *
 * Provides built-in templates and user-created custom templates.
 * Persists custom templates to localStorage.
 */
import { ref, computed } from 'vue'

export interface PromptTemplate {
  id: string
  title: string
  prompt: string
  category: string
  icon: string
  isBuiltIn: boolean
}

const STORAGE_KEY = 'pdfchat_prompt_templates'

const BUILT_IN_TEMPLATES: PromptTemplate[] = [
  // Analysis
  { id: 'summarize', title: 'Summarize', prompt: 'Provide a comprehensive summary of this document, highlighting the main points and conclusions.', category: 'Analysis', icon: 'summarize', isBuiltIn: true },
  { id: 'key-findings', title: 'Key Findings', prompt: 'What are the key findings and results presented in this paper?', category: 'Analysis', icon: 'lightbulb', isBuiltIn: true },
  { id: 'methodology', title: 'Methodology', prompt: 'Explain the methodology used in this paper in detail.', category: 'Analysis', icon: 'science', isBuiltIn: true },
  { id: 'contributions', title: 'Contributions', prompt: 'What are the main contributions of this paper to the field?', category: 'Analysis', icon: 'stars', isBuiltIn: true },
  { id: 'limitations', title: 'Limitations', prompt: 'What are the limitations and potential weaknesses mentioned or implied in this paper?', category: 'Analysis', icon: 'warning', isBuiltIn: true },

  // Review
  { id: 'strengths', title: 'Strengths', prompt: 'Identify the strengths of this paper, including its novelty, rigor, and significance.', category: 'Review', icon: 'thumb_up', isBuiltIn: true },
  { id: 'weaknesses', title: 'Weaknesses', prompt: 'Identify potential weaknesses, gaps, or areas for improvement in this paper.', category: 'Review', icon: 'thumb_down', isBuiltIn: true },
  { id: 'peer-review', title: 'Peer Review', prompt: 'Write a brief peer review of this paper, covering strengths, weaknesses, significance, and suggestions for improvement.', category: 'Review', icon: 'rate_review', isBuiltIn: true },

  // Understanding
  { id: 'explain-simple', title: 'Explain Simply', prompt: 'Explain the main ideas of this paper in simple terms that a non-expert could understand.', category: 'Understanding', icon: 'school', isBuiltIn: true },
  { id: 'related-work', title: 'Related Work', prompt: 'Summarize the related work and how this paper positions itself within the existing literature.', category: 'Understanding', icon: 'menu_book', isBuiltIn: true },
  { id: 'key-terms', title: 'Key Terms', prompt: 'List and define the key technical terms and concepts used in this paper.', category: 'Understanding', icon: 'dictionary', isBuiltIn: true },

  // Extraction
  { id: 'extract-data', title: 'Extract Data', prompt: 'Extract the main numerical results, statistics, and data points from this paper in a structured format.', category: 'Extraction', icon: 'table_chart', isBuiltIn: true },
  { id: 'extract-refs', title: 'Key References', prompt: 'List the most important references cited in this paper and briefly explain why they are significant.', category: 'Extraction', icon: 'link', isBuiltIn: true },
  { id: 'extract-equations', title: 'Key Equations', prompt: 'Identify and explain the most important equations and formulas in this paper.', category: 'Extraction', icon: 'functions', isBuiltIn: true },
]

export function usePromptTemplates() {
  const customTemplates = ref<PromptTemplate[]>([])

  // Load from localStorage
  function initialize() {
    try {
      const stored = localStorage.getItem(STORAGE_KEY)
      if (stored) customTemplates.value = JSON.parse(stored)
    } catch { /* ignore */ }
  }

  function persist() {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(customTemplates.value))
  }

  const allTemplates = computed(() => [...BUILT_IN_TEMPLATES, ...customTemplates.value])

  const categories = computed(() => {
    const cats = new Set<string>()
    for (const t of allTemplates.value) cats.add(t.category)
    return Array.from(cats)
  })

  function getByCategory(category: string): PromptTemplate[] {
    return allTemplates.value.filter(t => t.category === category)
  }

  function search(query: string): PromptTemplate[] {
    const q = query.toLowerCase().trim()
    if (!q) return allTemplates.value
    return allTemplates.value.filter(
      t => t.title.toLowerCase().includes(q) || t.prompt.toLowerCase().includes(q) || t.category.toLowerCase().includes(q)
    )
  }

  function addTemplate(template: Omit<PromptTemplate, 'id' | 'isBuiltIn'>) {
    const newTemplate: PromptTemplate = {
      ...template,
      id: `custom-${Date.now()}`,
      isBuiltIn: false,
    }
    customTemplates.value = [...customTemplates.value, newTemplate]
    persist()
    return newTemplate
  }

  function removeTemplate(id: string) {
    customTemplates.value = customTemplates.value.filter(t => t.id !== id)
    persist()
  }

  function updateTemplate(id: string, updates: Partial<PromptTemplate>) {
    const idx = customTemplates.value.findIndex(t => t.id === id)
    if (idx !== -1) {
      customTemplates.value[idx] = { ...customTemplates.value[idx], ...updates }
      customTemplates.value = [...customTemplates.value]
      persist()
    }
  }

  initialize()

  return {
    allTemplates,
    customTemplates,
    categories,
    getByCategory,
    search,
    addTemplate,
    removeTemplate,
    updateTemplate,
  }
}
