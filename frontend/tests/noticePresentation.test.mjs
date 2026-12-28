import assert from 'node:assert/strict'
import test from 'node:test'
import { companyWording, insightParts, isApplicationExpired, parseApplicationDeadline, normalizeLegalNarrative, proposalParts, strategyParts } from '../src/utils/noticePresentation.ts'

test('AI가 고른 구절만 본문 순서대로 강조하고 누락·중복·겹침은 무시한다', () => {
  const original = '공정 A+B(실증)에서 데이터 접근 권한과 비용을 정합니다.'
  const parts = proposalParts(original, ['접근 권한', '접근 권한과', '접근 권한', '<img>', 'A+B(실증)'], 2)
  assert.equal(parts.map(p => p.text).join(''), original)
  assert.deepEqual(parts.filter(p => p.bold).map(p => p.text), ['A+B(실증)', '접근 권한'])
  assert.deepEqual(proposalParts('최대 5억 원', []), [{text:'최대 5억 원', bold:false}])
})

test('제안 전략의 참여 역할, 인원, 과업과 대안은 저장된 문구에서만 강조한다', () => {
  for (const [section, text, expected] of [
    ['summary', '선택참여기관으로서 협업할 수 있는지 확인합니다. 동남권 필수 중소기업 2개사 이상과 협의합니다.',
      ['선택참여기관으로서 협업할 수 있는지', '동남권 필수 중소기업 2개사 이상']],
    ['summary', '연구원 3명 이상, 참여기업 2개사 이상, 보조금은 1억 원입니다.', ['3명 이상', '참여기업 2개사 이상']],
    ['action', '선택참여기관으로 설비 데이터 분석·AI 적용 설계와 산출물 구현 범위를 제안합니다.', ['설비 데이터 분석·AI 적용 설계']],
    ['action', '공고 밖 유상 용역·후속 사업화 협력 가능성만 별도로 검토합니다.', ['유상 용역·후속 사업화 협력']],
    ['action', '참가비는 30만 원입니다.', ['30만 원']],
    ['action', '현장 상황을 확인합니다.', []],
  ]) {
    const parts = strategyParts(text, section)
    assert.equal(parts.map(p => p.text).join(''), text)
    assert.deepEqual(parts.filter(p => p.bold).map(p => p.text), expected)
  }
  assert.equal(insightParts('중소기업 2개사 이상').some(p => p.bold), false)
})

test('공고 포인트 강조는 마감과 조건을 원문 그대로 표시한다', () => {
  for (const [text, expected] of [
    ['접수는 2026년 12월 18일부터 2027년 1월 11일 16시까지입니다.', '2027년 1월 11일 16시까지'],
    ['1단계 지원을 받은 기업만 신청 가능합니다.', '1단계 지원을 받은 기업만'],
    ['투자확약서는 인정되지 않습니다.', '투자확약서는 인정되지 않습니다'],
    ['기존 사업에서 작업 시간을 17.5% 절감했습니다.', '17.5% 절감'],
    ['정부지원금은 최대 1,500만 원입니다.', '최대 1,500만 원'],
  ]) {
    const parts = insightParts(text)
    assert.equal(parts.map(p => p.text).join(''), text)
    assert.deepEqual(parts.filter(p => p.bold).map(p => p.text), [expected])
  }
  const dense = '항목별 정부지원 비중은 60% 이상이며 기관부담금은 10% 이상입니다. '.repeat(10)
  assert.equal(insightParts(dense).filter(p => p.bold).length, 3)
  assert.deepEqual(insightParts('일반 설명입니다.'), [{ text: '일반 설명입니다.', bold: false }])
})

test('기존 공고 분석에도 설정 메뉴 이름과 올바른 조사를 표시한다', () => {
  const saved = '회사 프로필에는 지원 이력이 없습니다.\n\n현재 회사 정보에서 확인되지 않습니다.'
  const expected = '우리 회사 정보에는 지원 이력이 없습니다.\n\n우리 회사 정보에서 확인되지 않습니다.'
  assert.equal(companyWording(saved), expected)
  assert.equal(companyWording(expected), expected)
  assert.equal(companyWording('회사 프로필은 회사 프로필과 회사 프로필을 회사 프로필이 회사 프로필으로'),
    '우리 회사 정보는 우리 회사 정보와 우리 회사 정보를 우리 회사 정보가 우리 회사 정보로')
  assert.equal(companyWording('회사 등록 정보와 사용자 등록 정보'), '우리 회사 정보와 우리 회사 정보')
  assert.equal(companyWording('등록 정보에는 실적이 없습니다. 사업자 등록 정보에서 확인하세요.'),
    '우리 회사 정보에는 실적이 없습니다. 사업자 등록 정보에서 확인하세요.')
  assert.equal(companyWording(null), '')
  const unrelated = '사업자등록 정보, 사업자 등록 정보, 협력회사 정보, 기관소개 자료(기업 프로필)'
  assert.equal(companyWording(unrelated), unrelated)
})

const analysis = (deadline, reason = '', summary = '') => ({
  applicationDeadline: deadline, summary, proposal: { preparation: null },
  opportunity: { dimensions: [{ type: 'URGENCY', reason }] },
})
const now = Date.parse('2026-09-11T12:00:00+09:00')

test('open deadline overrides misleading summary and stale urgency closure text', () => {
  assert.equal(isApplicationExpired(analysis('2026-10-01 18:00', '마감 지남', '접수기간 종료 전까지 제출하며 이후 신청은 불가능합니다.'), now), false)
  assert.equal(isApplicationExpired(analysis(null, '신청 마감일은 2026년 10월 1일이며 분석일 기준 남은 20일입니다.', '접수기간 종료 전 준비합니다.'), now), false)
  assert.equal(isApplicationExpired(analysis(null, '', '접수기간 종료 상태입니다.'), now), false)
  assert.equal(isApplicationExpired(analysis('2026-09-10', '남은 20일입니다.'), now), true)
})

test('deadline time and date-only cutoff use Korea time including exact boundary', () => {
  const cutoff = Date.parse('2026-10-01T18:00:00+09:00')
  for (const value of ['2026-10-01 18:00', '2026년 10월 1일 18시 00분', '2026.10.01.(목) 18:00']) {
    assert.equal(parseApplicationDeadline(value), cutoff, value)
    assert.equal(isApplicationExpired(analysis(value), cutoff - 1), false)
    assert.equal(isApplicationExpired(analysis(value), cutoff), true)
  }
  const midnight = Date.parse('2026-10-02T00:00:00+09:00')
  assert.equal(parseApplicationDeadline('2026-10-01'), midnight)
  assert.equal(isApplicationExpired(analysis('2026-10-01'), midnight - 1), false)
  assert.equal(isApplicationExpired(analysis('2026-10-01'), midnight), true)
})

test('ranges use end date; unknown or ambiguous dates never force closure', () => {
  assert.equal(parseApplicationDeadline('2026-09-01 ~ 2026-10-01 18:00'), Date.parse('2026-10-01T18:00:00+09:00'))
  for (const value of ['', '상시 접수', '2026-02-30', '2026-09-01 ~ 10-01', '2026-09-01 또는 2026-10-01', '2026-10-01 25:00']) {
    assert.equal(parseApplicationDeadline(value), null, value)
    assert.equal(isApplicationExpired(analysis(value), now), false)
  }
})

test('stored legal prose preserves conditions and exceptions while normalizing endings', () => {
  const original = '성과는 각 기관 소유이다. 다만 별도 협의로 달리 정할 수 있다. 사전 확인이 필요하다. 공동연구 협약 존재 여부 확인'
  const expected = '성과는 각 기관 소유입니다. 다만 별도 협의로 달리 정할 수 있습니다. 사전 확인이 필요합니다. 공동연구 협약 존재 여부를 확인할 필요가 있습니다.'
  assert.equal(normalizeLegalNarrative(original), expected)
  assert.equal(normalizeLegalNarrative(expected), expected)
  assert.equal(normalizeLegalNarrative('지원 비율은 75.5%이다. 의무는 아니다.'), '지원 비율은 75.5%입니다. 의무는 아닙니다.')
})
