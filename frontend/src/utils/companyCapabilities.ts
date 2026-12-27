import type { ProposalPlan, StrategyCapabilityMatch } from '../api/types'

type Role = ProposalPlan['roles'][number]

const reviewDuty = /(?:투자|적격|선정|서류|신청|자격)\s*(?:심사|평가)(?:를|을)?\s*(?:수행|담당|진행|실시)|(?:심사|평가)\s*신청(?:서|자료)?[을를]?\s*접수/u

export function splitProposalRoles(roles: Role[] = []) {
  const participants: Role[] = []
  const contacts: Role[] = []
  for (const role of roles) {
    const namedContact = /(?:문의처|문의\s*창구|상담\s*창구|콜\s*센터|헬프\s*데스크)$/u.test(role.participant.trim())
    const guidance = /안내받|안내를 받|문의하|문의합|질의하|질의합|안내합|(?:문의|질의|상담).{0,20}(?:응답|답변|응대)/u
    const executes = /(?:개발|구축|운영|납품|실증|총괄|공동연구|산출물\s*제공)(?:을|를|도)?\s*(?:수행|담당|하|합|및)|과제\s*수행/u
    if (!executes.test(role.responsibility) && ((namedContact && guidance.test(role.responsibility))
      || reviewDuty.test(role.responsibility))) contacts.push(role)
    else participants.push(role)
  }
  return {participants, contacts}
}

export function contactLabel(role: Role) {
  return reviewDuty.test(role.responsibility) ? '접수·심사기관' : '문의처'
}

const registeredProject = /^회사 공개 사례:\s*사용자 등록 (완료 실적|진행 중 과제):\s*([^:]+)(?::\s*(.+))?$/u

export function capabilityText(match: StrategyCapabilityMatch) {
  const project = match.companyEvidenceId?.startsWith('case:') && match.confirmedFact.match(registeredProject)
  if (!project) return { label: '회사 역량·사례', text: match.confirmedFact }
  const [, status, name, detail] = project
  return detail ? { label: status + ' · ' + name, text: detail } : { label: status, text: name }
}

// Older responses sometimes contain the start of an explanation at the title limit.
export function proposalTitle(title: string): string {
  if (Array.from(title).length !== 120 || /[.!?]$/u.test(title)) return title
  return title.replace(/(니다\.)\s+[^.!?]+$/u, '$1')
}

export function companyCapabilities(items?: StrategyCapabilityMatch[] | null): StrategyCapabilityMatch[] {
  return (items ?? []).filter((item) =>
    /^(business|service|technology|case):[1-9]\d*$/u.test(item.companyEvidenceId ?? '')
    && Boolean(item.confirmedFact?.trim())
    && Boolean(item.strategicInterpretation?.trim()),
  )
}

// Older proposals clipped the second part of the outcome at 89 characters.
// Only suppress a fragment at that boundary. Keep the stored strategy intact.
export function proposalOutcome(value?: string | null): string {
  const text = value?.trim() ?? ''
  const boundary = text.lastIndexOf('다. ')
  if (boundary < 0) return text
  const decision = text.slice(boundary + 3)
  if (Array.from(decision).length !== 89 || /[.!?。]$/u.test(decision)) return text
  return decision.endsWith('다') ? text + '.' : text.slice(0, boundary + 2)
}
