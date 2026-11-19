import request from './request'
import type { ScoreStatistic } from '@/types/api'

export interface ScoreRange { lower: number; upper: number }
export interface EstimateScore {
  version: string
  dataVersion: string
  asOf: string
  latestEvidenceAt: string | null
  coverage: number
  lowCoverage: boolean
  range: ScoreRange | null
  point: number | null
}
export interface EstimateChapter {
  subject: string
  chapter: string
  weight: number
  independentSamples: number
  weightedSamples: number
  covered: boolean
  availableQuestions: number
  recommendedQuestions: number
  inventoryLimit: boolean
}
export interface LearningEstimateResult {
  score: EstimateScore
  chapters: EstimateChapter[]
  requestedQuestions: number
  unallocatedQuestions: number
}
export type ScoreSource = 'ESTIMATE' | 'MOCK'
export type DegreeType = 'academic' | 'professional'
export interface ScoreComparisonRequest {
  examCombo: string
  schoolId?: number
  majorCode?: string
  province?: string
  degreeType?: DegreeType
  scoreSource: ScoreSource
  mock408?: number
  politics?: number
  english?: number
  math?: number
  pageNum: number
}
export interface ComparisonMetric {
  range: ScoreRange
  exceedsOtherSubjectsMaximum: boolean
}
export interface ComparisonItem {
  statistic: ScoreStatistic
  degreeType: DegreeType | null
  conflict: boolean
  smallSample: boolean
  retest: ComparisonMetric | null
  minimum: ComparisonMetric | null
  median: ComparisonMetric | null
}
export interface ScoreComparisonResult {
  mode: 'DIFFERENCE' | 'OTHER_SUBJECTS_REQUIRED' | 'NO_408_SCORE' | 'DATA_UNAVAILABLE'
  scoreSource: ScoreSource
  score408: ScoreRange | null
  totalScore: ScoreRange | null
  estimate: EstimateScore | null
  notice: string
  groups: {
    id: number
    schoolId: number
    schoolName: string
    province: string
    possibleSamePool: boolean
    items: ComparisonItem[]
  }[]
  total: number
  pageNum: number
  pageSize: number
}

export const estimateStatus = (signal: AbortSignal) =>
  request.get<unknown, { enabled: boolean }>('/learning/estimate/status', { signal })
export const getLearningEstimate = (questionCount: number, signal: AbortSignal) =>
  request.get<unknown, LearningEstimateResult>('/learning/estimate', { params: { questionCount }, signal })
export const compareSchoolScores = (input: ScoreComparisonRequest, signal: AbortSignal) =>
  request.post<unknown, ScoreComparisonResult>('/schools/score-comparisons', input, { signal })
