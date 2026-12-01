import type { AssistantAction } from '@/types/api'
import { registeredAdmissionUrls } from '@/utils/admission-links'

const admissionUrls = new Set(registeredAdmissionUrls())
const legacyEvidenceHeading = /^(?:#{1,6}\s+|\*\*)?(?:查看依据|回答状态与依据|学习依据|参考来源|参考资料|参考文献)(?:[（(]\d+[）)])?\s*[：:]?(?:\*\*)?\s*$/
const legacyPracticeInstruction = /\s*点击[“「"]开始练习[”」"]，即可进入刷题页面作答。?/

export function answerWithoutSources(answer: string | undefined, actions?: AssistantAction[]) {
  if (answer?.trimStart().startsWith('以下为来源摘要')) return '此历史回答的资料不足，请重新提问以获取新的解答。'
  const lines = (answer ?? '').split('\n').filter(line => !/^相关审核资料\d+条.*查看依据/.test(line))
  const evidenceStart = lines.findIndex(line => legacyEvidenceHeading.test(line.trim()))
  const text = (evidenceStart < 0 ? lines : lines.slice(0, evidenceStart)).join('\n')
    .replace(/\[(?:[Ss]\d+|[\w.-]+#\d+)\]/g, '')
    .replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (link, label, url) => admissionUrls.has(url) ? link : label)
    .trim()
  return actions?.some(action => action.type === 'PRACTICE_CREATE')
    ? text.replace(legacyPracticeInstruction, '')
    : text
}

export function missingExampleTopic(text: string) {
  return /^\s*(?:请|帮我)?\s*(?:(?:用)?(?:一个)?(?:具体)?例子(?:讲解|解释)|举(?:个)?例(?:子)?)\s*[：:？?。！!]*\s*$/.test(text)
}
