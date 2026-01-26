import { get, post } from './index'

export interface PaperKnowledge {
  paper_id: string
  title: string
  authors: string[]
  research_area: string
  methods: string[]
  key_contributions: string[]
  quality_score: number
  recommendation: string
  user_rating: number | null
  analyzed_at: string
}

export interface ResearchTopic {
  name: string
  description: string
  paper_count: number
  trend: string
  key_papers: string[]
  related_methods: string[]
}

export interface Recommendation {
  paper_id: string
  title: string
  research_area: string
  recommendation: string
  personalized_score: number
}

export interface UserPreferences {
  top_topics: Array<{ name: string; weight: number }>
  top_methods: Array<{ name: string; weight: number }>
  top_authors: Array<{ name: string; weight: number }>
  papers_read: number
  papers_liked: number
  papers_disliked: number
  feedback_count: number
  preferred_depth: string
  daily_paper_limit: number
}

export interface KnowledgeStats {
  total_papers: number
  total_topics: number
  total_authors: number
  user_feedback_count: number
  papers_read: number
  papers_liked: number
  top_topics: string[]
}

export const knowledgeApi = {
  // Get knowledge base stats
  async getStats(): Promise<{ success: boolean; stats: KnowledgeStats; error?: string }> {
    return get('/knowledge/stats')
  },

  // List papers in knowledge base
  async listPapers(params?: { limit?: number; offset?: number }): Promise<{
    success: boolean
    papers: PaperKnowledge[]
    total: number
    error?: string
  }> {
    const query = new URLSearchParams()
    if (params?.limit) query.set('limit', params.limit.toString())
    if (params?.offset) query.set('offset', params.offset.toString())

    const queryStr = query.toString()
    return get(`/knowledge/papers${queryStr ? `?${queryStr}` : ''}`)
  },

  // Get paper details
  async getPaper(paperId: string): Promise<{
    success: boolean
    paper: PaperKnowledge & {
      datasets: string[]
      results_summary: string
      related_papers: string[]
      cited_by: string[]
      analysis_count: number
    }
    error?: string
  }> {
    return get(`/knowledge/papers/${encodeURIComponent(paperId)}`)
  },

  // Get similar papers
  async getSimilarPapers(paperId: string, limit?: number): Promise<{
    success: boolean
    similar_papers: Array<{
      paper_id: string
      title: string
      research_area: string
      methods: string[]
      quality_score: number
    }>
    error?: string
  }> {
    const query = limit ? `?limit=${limit}` : ''
    return get(`/knowledge/papers/${encodeURIComponent(paperId)}/similar${query}`)
  },

  // List research topics
  async listTopics(limit?: number): Promise<{
    success: boolean
    topics: ResearchTopic[]
    error?: string
  }> {
    const query = limit ? `?limit=${limit}` : ''
    return get(`/knowledge/topics${query}`)
  },

  // Get topic papers
  async getTopicPapers(topicName: string, limit?: number): Promise<{
    success: boolean
    papers: Array<{
      paper_id: string
      title: string
      quality_score: number
      recommendation: string
    }>
    error?: string
  }> {
    const query = limit ? `?limit=${limit}` : ''
    return get(`/knowledge/topics/${encodeURIComponent(topicName)}/papers${query}`)
  },

  // Get personalized recommendations
  async getRecommendations(limit?: number): Promise<{
    success: boolean
    recommendations: Recommendation[]
    error?: string
  }> {
    const query = limit ? `?limit=${limit}` : ''
    return get(`/knowledge/recommendations${query}`)
  },

  // Get user preferences
  async getPreferences(): Promise<{
    success: boolean
    preferences: UserPreferences
    error?: string
  }> {
    return get('/knowledge/preferences')
  },

  // Record feedback
  async recordFeedback(paperId: string, action: 'like' | 'dislike' | 'read' | 'skip', rating?: number): Promise<{
    success: boolean
    message?: string
    error?: string
  }> {
    const params = new URLSearchParams()
    params.set('paper_id', paperId)
    params.set('action', action)
    if (rating !== undefined) params.set('rating', rating.toString())

    return post(`/knowledge/feedback?${params.toString()}`)
  },
}

export default knowledgeApi
