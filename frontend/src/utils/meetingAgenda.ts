const submissionReviewPrefix = /^제출\s*여부\s*확인\s*:/
const normalized = (text: string) => text.replace(/\s+/gu, '').replace(/[.!?]+$/u, '')
// Match a short action heading with the same instruction in sentence form.
// Keep the verb and qualifiers so deciding the scope remains distinct from checking it.
const taskKey = (text: string) => normalized(agendaSentence(text))
  .replace(/(?:을|를)?(검토|확인|논의|협의|결정|준비|정리|확보|선정|확정)(?:합니다|한다)?$/u, '$1')
  .replace(/할지(?:결정합니다|정합니다)$/u, '할지결정')

// Keep conditional decisions conditional when displaying older, conversational agendas.
export function agendaSentence(item: string): string {
  const text = item.trim()
  if (!/^[^?？\n]+(?:[?？]|결정합니다\.)$/u.test(text)) return text
  const sentence = text
    .replace(/(결정|논의|협의|판단)할(?:까요| 것인가)[?？]$/u, '$1합니다.')
    .replace(/할 것인가[?？]$/u, '할지 결정합니다.')
    .replace(/(확인|검토|선택|추진|신청|참여|중단)할까요[?？]$/u, '$1할지 결정합니다.')
  if (/[?？]$/u.test(sentence)) return item
  return sentence
    .replace(/ (?:실제로 )?있는지,\s*있다면 /u, ' 있다면 ')
    .replace(/중 어느 (?:용도|유형|항목)인지 결정합니다\.$/u, '중 어디에 해당하는지 판단합니다.')
    .replace(/고려할 때 (차입|투자|상환|출자|채용)[을를] 검토할 수 있는 수준인지,\s*(?=[^,.]+ 중 어느 )/u,
      '고려해 $1 여력을 검토합니다. ')
    .replace(/수준인지,\s*(?=[^,.]+ 중 어느 )/u, '수준인지 판단합니다. ')
    .replace(/우선 확인할지 결정합니다\.$/u, '먼저 확인할지 정합니다.')
}

function heldDecision(item: string) {
  const conditional = item.replace(/(신청|참여)[을를]\s*전제로\s+(?!하|한|삼|두)/gu, '$1 요건을 충족한 경우에만 ')
  if (conditional !== item || /경우|면 |때|확인 후|조건|대안|중단|보류|가능|여력/u.test(item)) return conditional
  if (/인력|예산|분담금|조달 한도|참여 여부/u.test(item) && /(?:확정|결정|배정)합니다\.?$/u.test(item)) {
    return '선결조건을 충족하면 ' + item
  }
  return item
}

export function visibleMeetingAgenda(
  agenda: string[] = [],
  actions: Array<{ title: string; detail: string; completionCriterion?: string | null }> = [],
  onHold = false,
): string[] {
  // Ignore repeated actions, but preserve distinct decisions about the same subject.
  const seen = new Set(actions.flatMap(action =>
    [action.title, action.detail, action.completionCriterion ?? ''].map(taskKey)))
  return agenda.map(item => onHold ? heldDecision(item) : item).filter(item => {
    const key = taskKey(item)
    if (/(?:검토|논의|검토를\s*보류)할지\s*(?:결정|판단|검토|정)합니다\.?$/u.test(agendaSentence(item))) return false
    if (!key || submissionReviewPrefix.test(item.trim()) || seen.has(key)) return false
    seen.add(key)
    return true
  })
}
