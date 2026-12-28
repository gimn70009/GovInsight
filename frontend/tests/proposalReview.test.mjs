import assert from 'node:assert/strict'
import test from 'node:test'
import { proposalReview } from '../src/utils/proposalReview.ts'
import { splitProposalRoles, contactLabel } from '../src/utils/companyCapabilities.ts'
import { visibleMeetingAgenda } from '../src/utils/meetingAgenda.ts'

test('preserve stored action material when preparing the timeline for display', () => {
  const action = {title:'파트너 확인', detail:'참여 이력을 확인합니다.', material:'1단계 협약서와 참여 회신'}
  const data = {strategy:{plan:{actions:[action]}}}
  assert.equal(proposalReview(data).actions[0].material, '1단계 협약서와 참여 회신')
})

function requirement(title, detail, excerpt) {
  return { title, detail, source: {origin: 'ATTACHMENT', excerpt}, stage: 'APPLICATION', requirementLevel: 'MANDATORY' }
}

test('reuse the applicable numeric rules once and preserve alternatives and exceptions', () => {
  const growth = '매출 또는 고용 증가율 5% 이상, K-TOP 60점 이상 또는 KOGPS 4등급 이상입니다. 초기창업기업은 성장잠재력만 확인합니다.'
  const funding = '자기부담금은 과제 전체 사업비의 20% 이상입니다.'
  const contract = '2025년 4월 1일부터 2026년 12월 31일까지 투자계약을 체결해야 합니다.'
  const actions = ['성장성 기준 대조', '자기부담금 산정', '투자계약 확인', '투자계약 재검토', '매출 집계']
    .map(title => ({title, detail: '자료를 대조합니다.'}))
  const entry = requirement('성장성 또는 성장잠재력', growth, '성장성 매출 5% 이상')
  const data = {eligibilityChecklist:[entry], strategy:{plan:{actions}}}
  const snapshot = structuredClone(data)
  const review = proposalReview(data, [funding, contract])
  assert.deepEqual(review.actions.map(a => a.criterion), [growth, funding, contract, undefined, undefined])
  assert.deepEqual(data, snapshot)
  entry.source.origin = 'AI_RECOMMENDATION'
  assert.equal(proposalReview(data).actions[0].criterion, undefined)
  entry.source.origin = 'ATTACHMENT'
  entry.stage = 'AGREEMENT'
  assert.equal(proposalReview(data).actions[0].criterion, undefined)
  assert.equal(proposalReview(data, [funding, '다른 분야 자기부담금은 30%입니다.']).actions[1].criterion, undefined)
})

test('count lead only when the cited composition explicitly includes it', () => {
  const rule = requirement('구성', '필수 구성', '중소기업 2개사 이상 중 1개사는 주관기관으로 설정')
  const action = {title:'구성 확인',detail:'참여 의사를 확인합니다.',completionCriterion:'중소기업 두 곳과 주관기관의 참여를 확인합니다.'}
  const stop = {condition:'중소기업 두 곳 이상과 주관기관을 구성하지 못하면 중단합니다.',rationale:'필수 구성입니다.'}
  const data = {eligibilityChecklist:[rule],strategy:{plan:{actions:[action]},stopCriteria:[stop]}}
  const review = proposalReview(data)
  assert.match(review.criteria[0].condition, /두 곳 이상\(주관기관 포함\)으로 컨소시엄을 구성/u)
  assert.match(review.actions[0].completionCriterion, /두 곳\(주관기관 포함\)의 참여/u)
  rule.source.excerpt = '주관기관 외 중소기업 2개사 이상과 협력'
  assert.equal(proposalReview(data).criteria[0].condition, stop.condition)
})

test('separate review and information desks, retaining real delivery partners', () => {
  const bank = {participant:'투자협의회',responsibility:'투자심사 신청을 접수하고 투자 적격 심사를 수행합니다.'}
  const desk = {participant:'정책자금 전담 콜센터',responsibility:'인정 용도와 예외에 대한 공고 해석 문의에 응답합니다.'}
  const company = {participant:'공동기관',responsibility:'투자심사 자료를 제출하고 현장 실증을 담당합니다.'}
  const roles = splitProposalRoles([bank,desk,company])
  assert.deepEqual(roles.participants,[company])
  assert.deepEqual(roles.contacts.map(contactLabel),['접수·심사기관','문의처'])
})

test('condition commitments on prerequisites only for deferred proposals', () => {
  const agenda = ['주관기관 신청을 전제로 실증 범위를 결정합니다.', '투입 인력을 확정합니다.',
    '현장 접근이 불가능하면 참여 검토를 중단할지 정합니다.']
  assert.deepEqual(visibleMeetingAgenda(agenda, [], true), [
    '주관기관 신청 요건을 충족한 경우에만 실증 범위를 결정합니다.',
    '선결조건을 충족하면 투입 인력을 확정합니다.', agenda[2],
  ])
  assert.deepEqual(visibleMeetingAgenda(agenda),agenda)
})
