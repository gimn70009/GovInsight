import type { DocumentDetail, DocumentDetection } from '../api/types'

export const opportunityPriority = {
  HIGH: ['우선 검토', 'danger'],
  NORMAL: ['검토 권장', 'warning'],
  LOW: ['참고', 'neutral'],
} as const

export function awaitingAnalysisAction(action: DocumentDetection['analysisAction']) {
  return action === 'REANALYZING' || action === 'CHECKING'
}

export const formatDate = (value: string | null) =>
  value
    ? new Intl.DateTimeFormat('ko-KR', { year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(value))
    : '게시일 미확인'

export const formatDateTime = (value: string) =>
  new Intl.DateTimeFormat('ko-KR', { month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value))

export const formatBytes = (value: number | null) =>
  value == null ? '크기 미확인' : value < 1024 * 1024 ? `${Math.ceil(value / 1024)} KB` : `${(value / 1024 / 1024).toFixed(1)} MB`

const favorability = {
  FAVORABLE: ['유리한 변경', 'success'],
  UNFAVORABLE: ['불리한 변경', 'danger'],
  NEUTRAL: ['영향 없음', 'neutral'],
  NOT_APPLICABLE: ['비교 대상 없음', 'info'],
  REVIEW_REQUIRED: ['추가 검토 필요', 'warning'],
} as const

export function getChangeImpact(detail: DocumentDetail, value: NonNullable<DocumentDetail['analysis']>['favorableOrNot']) {
  if (detail.changeType === 'NEW_DOCUMENT') {
    return { label: '비교 대상 없음', tone: 'info', description: '처음 확인된 문서로 이전 버전이 없어요.' }
  }
  if (detail.changeType === 'UNCHANGED_DOCUMENT') {
    return { label: '변경 없음', tone: 'neutral', description: '이전 확인 이후 문서 내용이 달라지지 않았어요.' }
  }
  const [label, tone] = favorability[value]
  return { label, tone, description: '이전 버전과 비교했을 때 회사에 미치는 영향이에요.' }
}

export const isProposalSummary = (title: string) =>
  /(?:^|[>·\s])(?:요약문|요약서|사업\s*요약|제안\s*요약)(?:$|[>·\s])/u.test(title)

export const formatProposalDraftBody = (body: string) =>
  body.replace(
    /['"]?\[회사 확인 필요:\s*(.*?)\]['"]?(?:\s*(?:으로|로)\s*보완하겠습니다)?/gu,
    (_, item: string) => `${item.trim()}에 관한 내용은 회사 내부 검토 후 확정이 필요합니다.`,
  )
  .replace(/\.\s*\./gu, '.')

export function formatLegalFinding(value: string) {
  return value
    .replace(/\s*첨부\s*\d+개의\s*추출\s*텍스트가 없어 전체 자료 확인은 미완료입니다\./g, '')
    .replaceAll('자동 분석에서 이 항목의 검토 결과가 반환되지 않았습니다.', '검토가 완료되지 않았습니다. 원문을 확인해 주세요.')
    .replaceAll('자동 분석 중 오류가 발생하여 검토를 완료하지 못했습니다.', '검토 중 문제가 발생했습니다. 원문을 확인해 주세요.')
    .replaceAll('분석 결과의 근거를 원문과 대조하지 못해 판단을 보류했습니다.', '판단의 근거를 확인하지 못했습니다. 원문 확인이 필요합니다.')
    .replaceAll('관련 후보 문구를 찾았으나 의미를 자동 확정하지 못했습니다.', '관련 문구가 있으나, 제한 여부는 추가 확인이 필요합니다.')
    .trim()
}

export function splitLegalComparison(value: string) {
  const normalized = value.trim().replace(/[“”]/g, '')
  if (!normalized) return { current: '', similar: '' }
  const currentPrefix = '현재 공고:'
  const similarPrefix = '유사 공고:'
  const similarIndex = normalized.indexOf(similarPrefix)
  if (normalized.startsWith(currentPrefix) && similarIndex >= 0) {
    return {
      current: normalized.slice(currentPrefix.length, similarIndex).trim(),
      similar: normalized.slice(similarIndex + similarPrefix.length).trim(),
    }
  }
  if (normalized.startsWith(currentPrefix)) {
    return { current: normalized.slice(currentPrefix.length).trim(), similar: '' }
  }
  if (normalized.startsWith(similarPrefix)) {
    return { current: '', similar: normalized.slice(similarPrefix.length).trim() }
  }
  return { current: normalized, similar: '' }
}
