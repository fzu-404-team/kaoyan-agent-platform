import dataset from '../../../config/exam-analysis-408.json'

/**
 * 408 真题考情展示数据。
 * 数值来自第三方统计（见 source），口径未公开；本模块只做本项目自定规则的派生计算，
 * 规则同步记录在搭建文档“真题分析展示”小节，知识库生成脚本使用同一阈值。
 */
export interface ChapterStat {
  name: string
  questions: number
  totalScore: number
  scores: number[]
}

export interface PointStat {
  name: string
  subject: string
  yearCount: number
  score: number
  years?: number[]
  questions?: number
}

export interface ExamAnalysisData {
  schemaVersion: number
  exam: string
  source: {
    title: string
    url: string
    locator: string
    version: string
    retrievedAt: string
    contentSha256: string
    permissionNote: string
    importMode: string
  }
  years: number[]
  subjects: string[]
  summary: { totalQuestions: number; totalScore: number; totalKnowledgePoints: number; testedKnowledgePoints: number }
  bySubject: Record<string, { questions: number; score: number }>
  subjectTrend: Record<string, number[]>
  chapters: Record<string, ChapterStat[]>
  knowledgePointTiers: { high: PointStat[]; medium: PointStat[]; low: PointStat[]; rare: PointStat[] }
  neverTested: { name: string; subject: string }[]
  topKnowledgePoints: PointStat[]
  intermittent: { name: string; subject: string; avgGap: number }[]
  dataQuality: {
    expectedYearTotal: number
    subjectTrendYearTotals: number[]
    chapterYearTotals: number[]
    bySubjectScoreSum: number
    chapterScoreSum: number
    summaryTotalScore: number
    note: string
  }
}

export const examData = dataset as ExamAnalysisData

/** 趋势规则阈值：前9年对比近5年，变化超过20%且至少1分才算上升或下降。 */
export const TREND_RULES = {
  earlyYears: 9,
  recentYears: 5,
  changeRatio: 0.2,
  minChange: 1,
  intermittentZeroYears: 3,
  highFrequencyYears: 15,
  minorTotalScore: 40,
} as const

export type ChapterTag = '高频必考' | '近年上升' | '近年下降' | '间歇考察' | '分值较少' | '相对稳定'

export interface ChapterTrend {
  subject: string
  name: string
  questions: number
  totalScore: number
  scores: number[]
  average: number
  earlyAverage: number
  recentAverage: number
  zeroYears: number
  presentYears: number
  tags: ChapterTag[]
  share: number
}

function round1(value: number): number {
  return Math.round(value * 10) / 10
}

function mean(values: number[]): number {
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0
}

/** 按 TREND_RULES 为单个章节计算趋势标签；同一章节可有多个标签。 */
export function chapterTrend(subject: string, chapter: ChapterStat, grandTotal: number): ChapterTrend {
  const early = chapter.scores.slice(0, TREND_RULES.earlyYears)
  const recent = chapter.scores.slice(-TREND_RULES.recentYears)
  const earlyAverage = mean(early)
  const recentAverage = mean(recent)
  const zeroYears = chapter.scores.filter(score => score === 0).length
  const presentYears = chapter.scores.length - zeroYears
  const tags: ChapterTag[] = []
  if (presentYears >= TREND_RULES.highFrequencyYears) tags.push('高频必考')
  const diff = recentAverage - earlyAverage
  if (diff >= TREND_RULES.minChange && recentAverage >= earlyAverage * (1 + TREND_RULES.changeRatio)) tags.push('近年上升')
  else if (-diff >= TREND_RULES.minChange && recentAverage <= earlyAverage * (1 - TREND_RULES.changeRatio)) tags.push('近年下降')
  if (zeroYears >= TREND_RULES.intermittentZeroYears) tags.push('间歇考察')
  if (chapter.totalScore < TREND_RULES.minorTotalScore) tags.push('分值较少')
  if (!tags.length) tags.push('相对稳定')
  return {
    subject,
    name: chapter.name,
    questions: chapter.questions,
    totalScore: chapter.totalScore,
    scores: chapter.scores,
    average: round1(mean(chapter.scores)),
    earlyAverage: round1(earlyAverage),
    recentAverage: round1(recentAverage),
    zeroYears,
    presentYears,
    tags,
    share: grandTotal > 0 ? chapter.totalScore / grandTotal : 0,
  }
}

/** 全部章节趋势，share 为章节分值占全部章节分值合计的比例。 */
export function allChapterTrends(data: ExamAnalysisData = examData): ChapterTrend[] {
  const grandTotal = data.subjects.reduce((sum, subject) => sum + data.chapters[subject].reduce((t, c) => t + c.totalScore, 0), 0)
  return data.subjects.flatMap(subject => data.chapters[subject].map(chapter => chapterTrend(subject, chapter, grandTotal)))
}

/** 各科逐年分值，由章节逐年分值相加得到（与章节数据口径一致）。 */
export function subjectYearScores(data: ExamAnalysisData = examData): Record<string, number[]> {
  return Object.fromEntries(data.subjects.map(subject => [
    subject,
    data.years.map((_, index) => data.chapters[subject].reduce((sum, chapter) => sum + chapter.scores[index], 0)),
  ]))
}

/** 各科分值占比，按章节分值合计计算。 */
export function subjectShares(data: ExamAnalysisData = examData): { subject: string; score: number; share: number }[] {
  const totals = data.subjects.map(subject => ({ subject, score: data.chapters[subject].reduce((sum, c) => sum + c.totalScore, 0) }))
  const grand = totals.reduce((sum, item) => sum + item.score, 0)
  return totals.map(item => ({ ...item, share: grand > 0 ? item.score / grand : 0 }))
}

export type TierKey = 'high' | 'medium' | 'low' | 'rare'

export const TIER_META: Record<TierKey, { label: string; rule: string }> = {
  high: { label: '高频', rule: '考察≥10年' },
  medium: { label: '中频', rule: '考察5—9年' },
  low: { label: '低频', rule: '考察2—4年' },
  rare: { label: '极少', rule: '仅考察1年' },
}

/** 全部已考察知识点（四档合并），按分值降序。 */
export function allPoints(data: ExamAnalysisData = examData): PointStat[] {
  const tiers = data.knowledgePointTiers
  return [...tiers.high, ...tiers.medium, ...tiers.low, ...tiers.rare].sort((a, b) => b.score - a.score || b.yearCount - a.yearCount)
}

export function pointsOfSubject(subject: string, data: ExamAnalysisData = examData): PointStat[] {
  return allPoints(data).filter(point => point.subject === subject)
}

/** 有考察年份明细的知识点（TOP 列表或极少档），用于时间线展示。 */
export function pointYears(name: string, data: ExamAnalysisData = examData): number[] {
  const fromTop = data.topKnowledgePoints.find(point => point.name === name)?.years
  if (fromTop) return fromTop
  return data.knowledgePointTiers.rare.find(point => point.name === name)?.years ?? []
}

export function percent(value: number, digits = 1): string {
  return `${(value * 100).toFixed(digits)}%`
}
