import assert from 'node:assert/strict'
import test from 'node:test'
import { documentPresentation, evidenceAttachment, formatSupportScale, organizationEvidenceAttachment, preferredEvidenceSource, submissionConditionText, submissionFileLabel, submissionPosition, summaryDocuments, submissionDocumentName, summaryValue } from '../src/utils/businessSummary.ts'

const source = { origin: 'NOTICE_BODY', sectionTitle: '제출서류', excerpt: '모든 신청기업은 사업계획서를 제출한다.' }
const required = { title: '사업계획서', detail: '지정 서식 사용', requirementLevel: 'MANDATORY', stage: 'APPLICATION', source }
const analysis = items => ({ proposal: { preparation: { submissionDocuments: items } } })

test('saved fragments describe the action and preserve scope and counts', () => {
  assert.equal(submissionConditionText('제출 대상: 도입·공급기업'), '도입·공급기업이 제출합니다.')
  assert.equal(submissionConditionText('제출 대상: 대표자'), '대표자가 제출합니다.')
  assert.equal(submissionConditionText('- 공정자동화 시스템 상세 사양서(자유양식).'),
    '공정자동화 시스템 상세 사양서는 자유양식으로 작성해 주세요.')
  assert.equal(submissionConditionText('과제유형(신규 설비 구축, 기존 설비 고도화)을 확인 후 양식 작성.'),
    '과제 유형(신규 설비 구축, 기존 설비 고도화)을 확인한 후 양식을 작성해 주세요.')
  assert.equal(submissionConditionText('견적서 1부 / 비교견적서 2부 이상.'),
    '견적서 1부와 비교견적서 2부 이상을 준비해 주세요.')
  for (const fragment of ['제출 대상: 해당 시 개인', '대표자 면제 사유서(자유양식)', '서류 A / 서류 B',
    '신청서는 자유양식으로 작성해 주세요.', '유형2: 제출 대상 아님', '사본 또는 원본']) {
    assert.equal(submissionConditionText(fragment), fragment)
  }
  assert.equal(submissionConditionText('신청서(자유양식)', 'OPTIONAL'), '신청서(자유양식)')
})

test('source labels separate the notice number and file type without inventing metadata', () => {
  assert.deepEqual(submissionFileLabel('중기부_공고_제2026_677호_2027년_제조기반기업_공정자동화_구축_지원사업_수정_공고.hwpx'),
    { number: '중기부 공고 제2026-677호', title: '2027년 제조기반기업 공정자동화 구축 지원사업 수정 공고', extension: 'HWPX' })
  assert.deepEqual(submissionFileLabel('공고문_v1.2.PDF'), { number: null, title: '공고문 v1.2', extension: 'PDF' })
  assert.deepEqual(submissionFileLabel('신청 안내'), { number: null, title: '신청 안내', extension: '' })
})

test('page and row labels stay independent, including when only the row is known', () => {
  const position = location => submissionPosition({ sectionTitle: '제출서류 표', location })
  assert.deepEqual(position('표의 2행'), { page: null, label: '제출서류 표 2행' })
  assert.deepEqual(position('5쪽 · 표의 2행'), { page: '5쪽', label: '제출서류 표 2행' })
  assert.deepEqual(position('변환본 5쪽 · 표의 2행'), { page: '5쪽', label: '제출서류 표 2행' })
  assert.deepEqual(submissionPosition({ location: '변환본  4페이지' }), { page: '4쪽', label: '' })
  assert.deepEqual(position('제출서류 표 2행'), { page: null, label: '제출서류 표 2행' })
  assert.deepEqual(submissionPosition({ location: '5페이지' }), { page: '5쪽', label: '' })
})

test('submission titles retain copy counts omitted from cached display names', () => {
  for (const [title, documentNames] of [
    ['규모 확인서(최근 2개월 이내) 중 1부', ['규모 확인서(최근 2개월 이내) 중']],
    ['등록증 및 등기부등본 각 2부', ['등록증', '등기부등본']],
    ['계획서 3부 및 요약서 5매', ['계획서 3부', '요약서']],
  ]) {
    const item = { ...required, title, documentNames, conditions: ['기관별 제출'], formats: ['PDF'] }
    assert.deepEqual(documentPresentation(item).names, [title])
    assert.deepEqual(documentPresentation({ ...item, documentNames: [title] }).names, [title])
    assert.deepEqual(documentPresentation(item).conditions, item.conditions)
  }
})

test('missing values stay unknown while amount qualifiers and multiple deadlines remain intact', () => {
  for (const value of [null, undefined, '', '  ', '확인 필요', '원문에서 확인하지 못했습니다.']) assert.equal(summaryValue(value), null)
  for (const value of ['과제당 연간 최대 2억 원, 2년 이내 / 자부담 25% 이상', '총액 9.03억 원 내외 (연간 배분 확인 필요)', '온라인 10월 30일 18시\n원본 우편 11월 2일 도착분']) assert.equal(summaryValue(`  ${value}  `), value)
})

test('submission table preserves conditional and later-stage requirements and excludes ungrounded recommendations', () => {
  const conditional = { ...required, title: '협약 보증서', requirementLevel: 'CONDITIONAL', stage: 'AGREEMENT', appliesTo: '선정 기업만' }
  const excluded = [
    { ...required, requirementLevel: 'RECOMMENDED' },
    ...['COMPANY_INPUT', 'COMPANY_PROFILE', 'AI_RECOMMENDATION'].map(origin => ({ ...required, source: { ...source, origin } })),
    { ...required, source: { ...source, excerpt: '  ' } },
    { ...required, source: { origin: 'NOTICE_BODY' } },
    { ...required, source: undefined },
  ]
  assert.deepEqual(summaryDocuments(analysis([required, conditional, ...excluded])), [required, conditional])
  assert.deepEqual(summaryDocuments(null), [])
  assert.deepEqual(summaryDocuments({ proposal: {} }), [])
})

test('evidence links require one exact attachment name and a safe URL; filenames alone do not become required forms', () => {
  const item = { ...required, source: { ...source, origin: 'ATTACHMENT', attachmentName: '공고문.pdf' } }
  const file = { fileName: '공고문.pdf', downloadUrl: 'https://example.org/notice.pdf' }
  assert.equal(evidenceAttachment(item, [file]), file)
  assert.equal(evidenceAttachment(required, [file]), null)
  assert.equal(evidenceAttachment(item, [file, { ...file }]), null)
  assert.equal(evidenceAttachment(item, [{ ...file, fileName: '신청서.pdf' }]), null)
  for (const downloadUrl of ['javascript:alert(1)', 'data:text/html,hello', 'not a url']) assert.equal(evidenceAttachment(item, [{ ...file, downloadUrl }]), null)
})


test('only a verified PDF in the current attachments can replace a file and its page', () => {
  const original = { origin: 'ATTACHMENT', attachmentName: '공고.hwpx', location: '변환본 5쪽' }
  const file = { fileName: '공고.pdf', downloadUrl: 'https://example.org/notice.pdf', parseStatus: 'COMPLETED' }
  const verified = { ...original, preferredPdf: { ...file, location: '3쪽' } }
  assert.equal(preferredEvidenceSource(original, [file]), original)
  const displayed = preferredEvidenceSource(verified, [file])
  assert.equal(displayed.attachmentName, file.fileName)
  assert.equal(evidenceAttachment({ source: displayed }, [file]), file)
  assert.equal(submissionPosition(displayed).page, '3쪽')
  assert.equal(preferredEvidenceSource({ ...verified, preferredPdf: { ...file, location: null } }, [file]).location, null)
  assert.equal(preferredEvidenceSource(verified, [{ ...file, downloadUrl: 'https://example.org/another.pdf' }]), verified)
  assert.equal(preferredEvidenceSource(verified, [{ ...file, parseStatus: 'FAILED' }]), verified)
  const unsafe = { ...file, downloadUrl: 'javascript:void(0)' }
  const invalid = { ...original, preferredPdf: unsafe }
  assert.equal(preferredEvidenceSource(invalid, [unsafe]), invalid)
})

test('legacy PDF exports use the verified URL, matching stem and page together', () => {
  const hwpx = { fileName: '안내.hwpx', downloadUrl: 'https://example.org/?fileOrd=6', parseStatus: 'COMPLETED' }
  const pdf = { ...hwpx, downloadUrl: 'https://example.org/?fileOrd=7' }
  const source = { origin: 'ATTACHMENT', attachmentName: hwpx.fileName, attachmentUrl: hwpx.downloadUrl,
    preferredPdf: { fileName: '안내.pdf', downloadUrl: pdf.downloadUrl, location: '31쪽' } }
  const shown = preferredEvidenceSource(source, [hwpx, pdf])
  assert.equal(submissionPosition(shown).page, '31쪽')
  assert.equal(evidenceAttachment({ source: shown }, [hwpx, pdf]), pdf)
  assert.equal(evidenceAttachment({ source: { ...shown, preferredPdf: null } }, [hwpx, pdf]), null)
  const bad = { ...source, preferredPdf: { ...source.preferredPdf, downloadUrl: hwpx.downloadUrl } }
  assert.equal(preferredEvidenceSource(bad, [hwpx, pdf]), bad)
  for (const files of [[hwpx], [hwpx, pdf, pdf], [hwpx, { ...pdf, fileName: '다른.hwpx' }],
    [hwpx, { ...pdf, parseStatus: 'FAILED' }]]) {
    assert.equal(preferredEvidenceSource(source, files), source)
  }
})

test('same-name evidence opens only the identified attachment listed in the notice', () => {
  const first = { fileName: '공고.hwpx', downloadUrl: 'https://example.org/download?fileOrd=1' }
  const second = { ...first, downloadUrl: 'https://example.org/download?fileOrd=2' }
  const item = { source: { origin: 'ATTACHMENT', attachmentName: '공고.hwpx', attachmentUrl: second.downloadUrl } }
  assert.equal(evidenceAttachment(item, [first, second]), second)
  assert.equal(evidenceAttachment(item, [first]), null)
  assert.equal(evidenceAttachment(item, [{ ...second, fileName: '다른 공고.hwpx' }]), null)
})

test('organization evidence links use only their identified attachment and reject ambiguous or unsafe links', () => {
  const organization = { name: '한국진흥원', role: '시행기관', sourceType: 'ATTACHMENT', attachmentName: '공고문.pdf', excerpt: '시행기관: 한국진흥원' }
  const file = { fileName: '공고문.pdf', downloadUrl: 'https://example.org/notice.pdf' }
  assert.equal(organizationEvidenceAttachment(organization, [file]), file)
  assert.equal(organizationEvidenceAttachment({ ...organization, sourceType: 'NOTICE_BODY' }, [file]), null)
  assert.equal(organizationEvidenceAttachment(organization, [file, { ...file }]), null)
  assert.equal(organizationEvidenceAttachment(organization, [{ ...file, downloadUrl: 'javascript:alert(1)' }]), null)
})


test('independent submission guide renders without AI analysis and an empty guide does not revive old documents', () => {
  const guide = { documents: [required], notes: [] }
  assert.deepEqual(summaryDocuments(null, guide), [required])
  assert.deepEqual(summaryDocuments(analysis([{ ...required, title: '지난 서류' }]), guide), [required])
  assert.deepEqual(summaryDocuments(analysis([required]), { documents: [], notes: [] }), [])
  assert.deepEqual(summaryDocuments(analysis([required])), [required])
})


test('support amounts use readable Korean won units without changing business conditions', () => {
  const text = '유형1은 기업당 최대 42백만원(보조율 70%)로 H/W·S/W 및 검증을 지원하고 유형2는 검증비용으로 기업당 최대 3.5백만원을 지원합니다.'
  assert.equal(formatSupportScale(text), '유형1은 기업당 최대 4,200만 원(보조율 70%)로 H/W·S/W 및 검증을 지원하고 유형2는 검증비용으로 기업당 최대 350만 원을 지원합니다.')
  assert.equal(formatSupportScale('총 903백만 원 내외, 연간 최대 42백만원\n자부담 25% 이상 / 2년 이내'), '총 9억 300만 원 내외, 연간 최대 4,200만 원\n자부담 25% 이상 / 2년 이내')
  assert.equal(formatSupportScale('42백만원(70%), 3.5백만원 / 월'), '4,200만 원(70%), 350만 원 / 월')
})

test('currency conversion is exact for decimal amounts, comma groups and large numbers', () => {
  const cases = [
    ['42,000,000원', '4,200만 원'], ['3,500천원', '350만 원'],
    ['0.5억원', '5,000만 원'], ['9.03억 원', '9억 300만 원'],
    ['1.2345억원', '1억 2,345만 원'], ['0.000001백만원', '1원'],
    ['42.001백만원', '4,200만 1,000원'], ['3.5천원', '3,500원'],
    ['0백만원', '0원'], ['-3.5백만원', '-350만 원'], ['+42백만원', '+4,200만 원'],
    ['1,234,567백만원', '1조 2,345억 6,700만 원'],
    ['9,007,199,254,740,993원', '9,007조 1,992억 5,474만 993원'],
  ]
  for (const [input, output] of cases) {
    assert.equal(formatSupportScale(input), output, input)
    assert.equal(formatSupportScale(output), output, `idempotent: ${output}`)
  }
})

test('both ends of explicit and shared-unit ranges keep their values', () => {
  for (const separator of ['~', ' ~ ', '∼', '–', '-', '부터 ']) {
    assert.equal(formatSupportScale(`3.5${separator}42백만원`), `350만 원${separator}4,200만 원`)
  }
  assert.equal(formatSupportScale('3.5백만원~42백만원 이하'), '350만 원~4,200만 원 이하')
  assert.equal(formatSupportScale('42백만원, 50백만원'), '4,200만 원, 5,000만 원')
  assert.equal(formatSupportScale('42백만원/50백만원'), '4,200만 원/5,000만 원')
})

test('uncertain money expressions, compound amounts and non-won values remain unchanged', () => {
  for (const value of [
    '1억 5천만원', '1억5,000만원', '3조 2억 5천만원',
    '42·50백만원', '42, 50백만원', '10~20~30백만원',
    '1,23백만원', '1.2.3백만원', '1e3백만원', '1e-3백만원',
    '0.0000001백만원', '0.5원', '0.0015~3백원',
    '1~1,23백만원', '42백만 달러', 'USD 42 million',
    '지원액 42 (단위: 백만원)', '보조율 70%, 3.5개월, 2026-10-19', '확인 필요',
  ]) assert.equal(formatSupportScale(value), value, value)
})


test('document presentation separates verified names from formats and conditions without changing evidence', () => {
  const item = { ...required, documentNames: ['사업자등록증', '법인등기부등본'], formats: ['PDF'],
    conditions: ['법인기업은 두 서류를 모두 제출합니다.'], detail: '각 1부를 준비해 주세요.' }
  assert.deepEqual(documentPresentation(item), {
    names: ['사업자등록증', '법인등기부등본'], formats: ['PDF'],
    conditions: ['법인기업은 두 서류를 모두 제출합니다.'], description: '각 1부를 준비해 주세요.',
  })
  assert.equal(item.source.excerpt, source.excerpt)
})

test('legacy guidance is kept in a disclosure and missing conditional criteria are not invented', () => {
  const legacy = { ...required, detail: '증빙자료\n사업계획 내 기재사항 증빙 등\n발표자료\nPDF', requirementLevel: 'CONDITIONAL' }
  assert.deepEqual(documentPresentation(legacy).names, ['사업계획서'])
  assert.equal(documentPresentation(legacy).description, null)
  assert.deepEqual(documentPresentation(legacy).conditions, [legacy.detail])
  const unknown = { ...required, documentNames: ['확인서'], detail: null, requirementLevel: 'CONDITIONAL' }
  assert.deepEqual(documentPresentation(unknown).conditions, [])
  const legacyUnknown = { ...unknown, conditions: ['원문에 ‘해당 시 제출’로 명시되어 있습니다. 구체적인 적용 대상은 원문을 확인해 주세요.'] }
  assert.deepEqual(documentPresentation(legacyUnknown).conditions, [])
})


test('submission names remove administrative table markers but retain identifying numbers and targets', () => {
  const cases = [
    ['해당시 ④ (증빙서류) 기업신용평가등급 확인서', '기업신용평가등급 확인서'],
    ['해당 시 제출 ④ (증빙서류) 기업신용평가등급 확인서', '기업신용평가등급 확인서'],
    ['필수: 1. [붙임 4] 사업계획서', '사업계획서'],
    ['② (제출서류) [별지 제2호] 신청서', '신청서'],
    ['[선택] 실적증명서', '실적증명서'],
    ['EU 수출실적 증빙양식(해당 시)', 'EU 수출실적 증빙양식'],
    ['4대 사회보험 가입자 명부', '4대 사회보험 가입자 명부'],
    ['최근 3년간 표준재무제표증명원 각 1부', '최근 3년간 표준재무제표증명원 각 1부'],
    ['2026년 (개인) 신용정보 동의서', '2026년 (개인) 신용정보 동의서'],
    ['필수 교육 이수확인서', '필수 교육 이수확인서'],
    ['(법인) 사업자등록증 또는 법인등기부등본', '(법인) 사업자등록증 또는 법인등기부등본'],
    ['ISO 9001 인증서', 'ISO 9001 인증서'],
  ]
  for (const [input, expected] of cases) {
    assert.equal(submissionDocumentName(input), expected, input)
    assert.equal(submissionDocumentName(expected), expected, `idempotent: ${expected}`)
  }
})

test('old and structured responses share clean names without mutating evidence or inferring labels', () => {
  const title = '해당시 ④ (증빙서류) 기업신용평가등급 확인서'
  const original = { ...required, title, requirementLevel: null, stage: null,
    formats: [' HWPX ', 'pdf', 'PDF', ''], source: { ...source, excerpt: title } }
  for (const item of [original, { ...original, documentNames: [title] }]) {
    const before = structuredClone(item)
    assert.deepEqual(documentPresentation(item).names, ['기업신용평가등급 확인서'])
    assert.deepEqual(documentPresentation(item).formats, ['HWPX', 'PDF'])
    assert.deepEqual(item, before)
  }
})
