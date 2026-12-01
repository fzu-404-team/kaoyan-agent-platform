import chapterMap from '../../../config/exam-408-chapter-map.json'
import { TREND_RULES, examData } from '@/utils/exam-analysis'

/**
 * exam-priority-rules-v1：错题证据结合408真题章节累计分的复习排序。
 * 与 kaoyan-agent/exam_priority.py 规则一致，两端用 tests/exam-priority-sample.json 核对相同结果。
 * 真题分数为第三方统计、口径未公开（仅在代码中说明，页面不显示来源提醒），只调节排序，不估分。
 */
export const PRIORITY_LIMIT = 5
export const HOT_LIMIT = 5
const HOT_SCORE_RANK = 10
// 与 Python exam_priority.SMALL_SAMPLE 一致；2026-11-19 为课堂演示由 5 下调为 1。
const SMALL_SAMPLE = 1

export interface ExamChapterRef {
  subject: string
  name: string
  totalScore: number
  highFrequency: boolean
  label: string
}

export interface ChapterPriority {
  chapter: ExamChapterRef
  attempts: number
  wrong: number
  points: string[]
  priority: number
  smallSample: boolean
}

export interface ExamPriorityResult {
  priorities: ChapterPriority[]
  untouchedHot: ExamChapterRef[]
  unmapped: string[]
  hasEvidence: boolean
}

export interface PointEvidence {
  knowledgePoint: string
  questionCount: number
  correctCount: number
}

const chapters: ExamChapterRef[] = examData.subjects.flatMap(subject =>
  examData.chapters[subject].map(chapter => ({
    subject,
    name: chapter.name,
    totalScore: chapter.totalScore,
    highFrequency: chapter.scores.filter(score => score > 0).length >= TREND_RULES.highFrequencyYears,
    label: `${subject}·${chapter.name}`,
  })),
)
const byLabel = new Map(chapters.map(chapter => [chapter.label, chapter]))
const keywords: [string, ExamChapterRef][] = chapterMap.chapters.flatMap(row => {
  const chapter = byLabel.get(`${row.subject}·${row.chapter}`)
  return chapter ? row.keywords.map(word => [word.toLowerCase(), chapter] as [string, ExamChapterRef]) : []
})
/** Code-point order, same as Python string comparison (ties only). */
const cmp = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0)
const maxScore = Math.max(...chapters.map(chapter => chapter.totalScore))
const byScore = [...chapters].sort((a, b) => b.totalScore - a.totalScore || cmp(a.subject, b.subject) || cmp(a.name, b.name))
const topScored = new Set(byScore.slice(0, HOT_SCORE_RANK))

/** 最长关键词命中的章节；不同章节的最长关键词同长时视为未对应。 */
export function chapterOf(knowledgePoint: string, subject?: string): ExamChapterRef | null {
  const text = knowledgePoint.toLowerCase()
  let best = 0
  let hits = new Set<ExamChapterRef>()
  for (const [word, chapter] of keywords) {
    if (subject && chapter.subject !== subject) continue
    if (!text.includes(word)) continue
    if (word.length > best) {
      best = word.length
      hits = new Set([chapter])
    } else if (word.length === best) {
      hits.add(chapter)
    }
  }
  return hits.size === 1 ? [...hits][0] : null
}

function round3(value: number): number {
  return Math.round(value * 1000) / 1000
}

/** 按章节汇总区间作答与错误，错误分 (W+1)/(A+2) 乘以 0.5+0.5×考频系数。 */
export function analyzeExamPriority(points: PointEvidence[]): ExamPriorityResult {
  const totals = new Map<ExamChapterRef, { attempts: number; wrong: number; names: Map<string, number> }>()
  const unmapped: string[] = []
  const evidence = points.filter(point => point.knowledgePoint && Number.isInteger(point.questionCount)
    && Number.isInteger(point.correctCount) && point.correctCount >= 0 && point.correctCount <= point.questionCount)
  for (const point of evidence) {
    const chapter = chapterOf(point.knowledgePoint)
    if (!chapter) {
      if (!unmapped.includes(point.knowledgePoint)) unmapped.push(point.knowledgePoint)
      continue
    }
    const wrong = point.questionCount - point.correctCount
    const total = totals.get(chapter) ?? { attempts: 0, wrong: 0, names: new Map<string, number>() }
    total.attempts += point.questionCount
    total.wrong += wrong
    if (wrong) total.names.set(point.knowledgePoint, (total.names.get(point.knowledgePoint) ?? 0) + wrong)
    totals.set(chapter, total)
  }
  const priorities: ChapterPriority[] = []
  for (const [chapter, total] of totals) {
    if (total.wrong <= 0) continue
    const factor = chapter.totalScore / maxScore
    priorities.push({
      chapter,
      attempts: total.attempts,
      wrong: total.wrong,
      points: [...total.names].sort((a, b) => b[1] - a[1] || cmp(a[0], b[0])).slice(0, 3).map(([name]) => name),
      priority: round3((total.wrong + 1) / (total.attempts + 2) * (0.5 + 0.5 * factor)),
      smallSample: total.attempts < SMALL_SAMPLE,
    })
  }
  priorities.sort((a, b) => b.priority - a.priority || b.wrong - a.wrong
    || cmp(a.chapter.subject, b.chapter.subject) || cmp(a.chapter.name, b.chapter.name))
  const untouchedHot = totals.size
    ? byScore.filter(chapter => !totals.has(chapter) && (chapter.highFrequency || topScored.has(chapter))).slice(0, HOT_LIMIT)
    : []
  return { priorities: priorities.slice(0, PRIORITY_LIMIT), untouchedHot, unmapped, hasEvidence: evidence.length > 0 }
}
