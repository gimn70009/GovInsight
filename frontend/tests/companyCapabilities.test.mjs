import assert from 'node:assert/strict'
import test from 'node:test'
import { capabilityText, companyCapabilities, proposalOutcome, proposalTitle, splitProposalRoles } from '../src/utils/companyCapabilities.ts'

test('separate an information desk without hiding a partner that runs the help desk', () => {
  const desk = {participant: '사업 전담 콜센터', responsibility: '적용 요건을 안내받습니다.', discussion: '인정 용도'}
  const partner = {...desk, participant: '지역 상담창구', responsibility: '교육 프로그램을 운영하고 수강 절차를 안내합니다.'}
  const company = {...desk, participant: '도입기업'}
  assert.deepEqual(splitProposalRoles([desk, partner, company]), {contacts: [desk], participants: [partner, company]})
  assert.deepEqual(splitProposalRoles(), {contacts: [], participants: []})
})

test('show the project status once and preserve the registered description', () => {
  const project = {companyEvidenceId: 'case:1', confirmedFact: '회사 공개 사례: 사용자 등록 완료 실적: 생산 관리: 조회 시간 감소: 10%'}
  assert.deepEqual(capabilityText(project), {label: '완료 실적 · 생산 관리', text: '조회 시간 감소: 10%'})
  assert.deepEqual(capabilityText({...project, confirmedFact: '회사 공개 사례: 사용자 등록 진행 중 과제: 현장 실증'}),
    {label: '진행 중 과제', text: '현장 실증'})
  assert.equal(capabilityText({...project, confirmedFact: '회사 공개 사례: 설비 운전 이력'}).text, '회사 공개 사례: 설비 운전 이력')
})

test('only discard a dangling explanation at the storage limit after a complete title sentence', () => {
  const fragment = ' 이는 실적을 연결한'
  const title = '활용을 검토합니다.'.padStart(120 - fragment.length, '가')
  assert.equal(proposalTitle(title + fragment), title)
  assert.equal(proposalTitle('업무를 구분합니다. 역할은 협의합니다.'), '업무를 구분합니다. 역할은 협의합니다.')
  assert.equal(proposalTitle('가'.repeat(120)), '가'.repeat(120))
})

const old = {
  confirmedFact: '제출서류로 참여기업의 최근 3개년 결산재무제표 제출을 요구합니다.',
  strategicInterpretation: '재무제표 준비 여부를 확인합니다.',
}
const company = {
  companyEvidenceId: 'service:1',
  confirmedFact: '회사는 제조 AI 에이전트 설계·개발 서비스를 제공합니다.',
  strategicInterpretation: '제조 AI 실증 과업의 설계에 활용합니다.',
}

test('legacy notice or company prose is not relabeled as grounded company capability', () => {
  assert.deepEqual(companyCapabilities([old, { ...old, confirmedFact: '회사는 제조 AI 기술을 보유합니다.' }]), [])
  assert.deepEqual(companyCapabilities([old, company]), [company])
  assert.equal(old.confirmedFact, '제출서류로 참여기업의 최근 3개년 결산재무제표 제출을 요구합니다.')
})

test('only company catalog references with complete content are displayed', () => {
  for (const companyEvidenceId of [null, '', 'NOTICE_BODY', 'unknownFields:1', 'service:0']) {
    assert.deepEqual(companyCapabilities([{ ...company, companyEvidenceId }]), [])
  }
  assert.deepEqual(companyCapabilities([{ ...company, confirmedFact: ' ' }]), [])
  assert.deepEqual(companyCapabilities([{ ...company, strategicInterpretation: '' }]), [])
  assert.deepEqual(companyCapabilities(undefined), [])
  assert.deepEqual(companyCapabilities(null), [])
  assert.deepEqual(companyCapabilities([]), [])
  assert.deepEqual(companyCapabilities([{ ...company, companyEvidenceId: 'case:7' }]),
    [{ ...company, companyEvidenceId: 'case:7' }])
})

test('omit only a clipped legacy decision and keep valid figures and complete sentences', () => {
  const comparison = '처리 시간과 1.5초 기준을 비교합니다.'
  const fragment = '해당 회차 참여 검토'
  const tail = '가'.repeat(89 - fragment.length) + fragment
  assert.equal(proposalOutcome(comparison + ' ' + tail), comparison)
  assert.equal(proposalOutcome(comparison + ' ' + tail + '를 중단합니다.'), comparison + ' ' + tail + '를 중단합니다.')
  assert.equal(proposalOutcome(comparison + ' ' + tail.slice(0, -3) + '합니다'), comparison + ' ' + tail.slice(0, -3) + '합니다.')
  assert.equal(proposalOutcome(undefined), '')
})
