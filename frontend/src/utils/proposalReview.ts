import type { DocumentAnalysis, ProposalPlan } from '../api/types'

type Preparation = NonNullable<DocumentAnalysis['proposal']['preparation']>
type Action = ProposalPlan['actions'][number]
const compact = (value: string) => value.replace(/\s+/gu, '')
const numbers = (value: string) => compact(value).match(/\d+(?:\.\d+)?(?:%|점|등급|억원|만원|원|년|개월|일)/gu) ?? []

// Keep thresholds and their exceptions in the same passage. A value by itself
// cannot tell the reader which applicant or expense it applies to.
function actionReference(action: Action, requirements: Preparation['eligibilityChecklist'], points: string[]) {
  const context = compact(action.title + action.detail)
  const existing = new Set(numbers(context + (action.completionCriterion ?? '')))
  const addsValue = (line: string) => numbers(line).some(value => !existing.has(value))
  const matchesByTitle = requirements.filter(item => {
    const terms = item.title.match(/[가-힣A-Za-z-]{3,}/gu) ?? []
    if (!terms.some(term => context.includes(term) && item.source?.excerpt?.includes(term))) return false
    return /(?:%|점|등급|억 원|만 원)\s*(?:이상|이하|미만|초과|증가|감소)/u.test(item.detail)
  })
  if (matchesByTitle.length === 1 && addsValue(matchesByTitle[0].detail)) return matchesByTitle[0].detail
  const topics = [
    /(?:자기|민간|기관|기업)부담금/u,
    /투자계약|투자유치액/u,
  ]
  for (const topic of topics) {
    const term = context.match(topic)?.[0]
    if (!term) continue
    const matches = points.filter(line => compact(line).includes(term) && addsValue(line)
      && /(?:%|억\s*원|만\s*원|년\s*\d+월)/u.test(line))
    if (matches.length === 1) return matches[0]
  }
}

// Use only the current notice. Do not infer that every consortium includes
// the lead in its minimum count or alter the underlying application checklist.
export function proposalReview(preparation: Preparation, points: string[] = []) {
  const requirements = (preparation.eligibilityChecklist ?? []).filter(item =>
    item.stage === 'APPLICATION' && item.requirementLevel === 'MANDATORY'
    && (item.source?.origin === 'ATTACHMENT' || item.source?.origin === 'NOTICE_BODY'))
  const lead = requirements.map(item => compact(item.source?.excerpt ?? '').match(
    /중소기업(\d+)개사이상중1개사(?:는|를)주관기관으로(?:설정|지정|선정)/u,
  )?.[1]).filter(Boolean)
  function clarify(line: string) {
    if (new Set(lead).size !== 1) return line
    return line.replace(/중소기업\s*(\d+\s*개사|두\s*곳|세\s*곳)(\s*이상)?(?:과|와|\s*및)\s*주관기관(?=을|의)/gu,
      (phrase, count: string, minimum = '') => {
        const n = count.startsWith('두') ? 2 : count.startsWith('세') ? 3 : parseInt(count)
        return n === Number(lead[0]) ? '중소기업 ' + count + minimum + '(주관기관 포함)' : phrase
      }).replace('(주관기관 포함)을 구성', '(주관기관 포함)으로 컨소시엄을 구성')
  }
  const seen = new Set<string>()
  const actions = (preparation.strategy.plan?.actions ?? []).map(action => {
    const reference = actionReference(action, requirements, points)
    const criterion = reference && !seen.has(reference) ? reference : undefined
    if (criterion) seen.add(criterion)
    return { ...action, criterion, detail: clarify(action.detail),
      completionCriterion: action.completionCriterion && clarify(action.completionCriterion) }
  })
  const criteria = (preparation.strategy.stopCriteria ?? []).filter(item => item?.condition).map(item => ({
    ...item, condition: clarify(item.condition), rationale: clarify(item.rationale),
  }))
  return { actions, criteria }
}
