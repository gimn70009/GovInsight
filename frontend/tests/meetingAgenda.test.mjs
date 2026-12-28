import assert from 'node:assert/strict'
import test from 'node:test'
import { agendaSentence, visibleMeetingAgenda } from '../src/utils/meetingAgenda.ts'

test('separate a prerequisite from the decision in saved conversational agendas', () => {
  assert.equal(agendaSentence('조달할 비용이 실제로 있는지, 있다면 운전자금과 시설자금 중 어느 용도인지 결정할까요?'),
    '조달할 비용이 있다면 운전자금과 시설자금 중 어디에 해당하는지 판단합니다.')
  assert.equal(agendaSentence('재무상태를 고려할 때 차입을 검토할 수 있는 수준인지, 융자와 이차보전 중 어느 경로를 우선 확인할까요?'),
    '재무상태를 고려해 차입 여력을 검토합니다. 융자와 이차보전 중 어느 경로를 먼저 확인할지 정합니다.')
  assert.equal(agendaSentence('참여 의사가 있는지, 있다면 공공과 민간 중 어느 유형인지 결정합니다.'),
    '참여 의사가 있다면 공공과 민간 중 어디에 해당하는지 판단합니다.')
  assert.equal(agendaSentence('예산을 고려할 때 채용을 검토할 수 있는 수준인지, 두 직무 중 어느 쪽을 우선 검토할까요?'),
    '예산을 고려해 채용 여력을 검토합니다. 두 직무 중 어느 쪽을 우선 검토할지 결정합니다.')
  assert.equal(agendaSentence('실증처가 없으면 검토를 중단할 것인가?'), '실증처가 없으면 검토를 중단할지 결정합니다.')
})

test('preserve alternatives, quoted speech and existing decisions and deduplicate after formatting', () => {
  const decision = '국내에서 실증할지 결정합니다.'
  const question = '국내에서 실증할 것인가?'
  assert.equal(agendaSentence(question), decision)
  assert.deepEqual(visibleMeetingAgenda([decision, question]), [decision])
  for (const text of ['개발인지, 실증인지 결정합니다.', '문의 내용은 “참여할까요?”입니다.', '참여가 가능한가요?']) {
    assert.equal(agendaSentence(text), text)
  }
})

test('old generated file checks stay out of the meeting agenda', () => {
  const decisions = ['참여 역할을 결정합니다.', '제출 여부 확인 담당자를 결정합니다.']
  const packed = '제출 여부 확인: 계획서 — 원문을 확인합니다.\n제출 여부 확인: 확약서 — 원문을 확인합니다.'
  assert.deepEqual(visibleMeetingAgenda([...decisions, packed, '  제출 여부 확인: 재무제표']), decisions)
})

test('ordinary agenda entries remain unique and missing agendas are empty', () => {
  const decision = '담당자가 제출 여부 확인: 자료를 대조합니다.'
  assert.deepEqual(visibleMeetingAgenda([decision, decision]), [decision])
  assert.deepEqual(visibleMeetingAgenda(), [])
})

test('remove duplicate action wording but keep a separate meeting decision', () => {
  const actions = [{title: '실증 범위 협의', detail: '실증 범위를 협의합니다.', completionCriterion: '회신을 받습니다.'}]
  const decision = '실증 범위를 어느 공정까지 확대할지 결정합니다.'
  assert.deepEqual(visibleMeetingAgenda(['실증 범위 협의', '실증 범위를  협의합니다', '회신을 받습니다.', decision], actions), [decision])
})

test('compare action headings and sentence endings without conflating different decisions', () => {
  const actions = [{title: '파트너 의사 확인', detail: '실증 장소를 협의합니다.'}]
  const choice = '실증 장소를 확정합니다.'
  const scope = '어느 설비를 시험할지 정합니다.'
  assert.deepEqual(visibleMeetingAgenda(['파트너 의사를 확인합니다.', '실증 장소 협의', choice,
    scope, '어느 설비를 시험할지 결정합니다.'], actions), [choice, scope])
  assert.equal(agendaSentence('실증 장소를 결정할 것인가?'), '실증 장소를 결정합니다.')
})

test('omit repeated requests to decide whether to review while keeping concrete options', () => {
  const decision = '실증처가 없으면 검토를 중단할지 결정합니다.'
  assert.deepEqual(visibleMeetingAgenda(['자금 검토를 보류할지 결정합니다.', '조달 경로를 검토할지 결정합니다.', decision]), [decision])
})
