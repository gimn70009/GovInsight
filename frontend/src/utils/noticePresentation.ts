import type { DocumentAnalysis } from '../api/types'

// Older analyses can use several names for the same settings tab. Only apply to generated prose.
const companyReference = /(?<![\p{L}\p{N}_])(?:현재[ \t]+)?(?:(?:우리[ \t]*)?회사(?:의)?[ \t]*(?:등록[ \t]*)?(?:정보|프로필(으로|은|을|과|이(?=\s|$|[.,]))?)|사용자[ \t]*등록[ \t]*정보)/gu
const registrationReference = /(?:^|(?<=[.!?]\s))(?:현재[ \t]+)?등록 정보(?=에는|에서|만으로)/gmu
const companyParticles: Record<string, string> = { 으로: '로', 은: '는', 을: '를', 과: '와', 이: '가' }

export function companyWording(text: string | null | undefined): string {
  if (!text) return ''
  return text
    .replace(companyReference, (_, particle: string) => '우리 회사 정보' + (companyParticles[particle] ?? ''))
    .replace(registrationReference, '우리 회사 정보')
    .replace(/우리 회사 정보에는 ([^.!?。,\n]{1,80}[이가]) 없어 우리 회사 정보에서 확인되지 않습니다/gu,
      '우리 회사 정보에서 $1 확인되지 않습니다')
}

// Highlight literal spans in the saved prose. Never infer eligibility or a deadline here.
const insightPattern = new RegExp([
  // A deadline or time, but not the opening date of a range.
  String.raw`(?:20\d{2}년\s*)?\d{1,2}월\s*\d{1,2}일(?:\s*\([월화수목금토일]\))?(?:\s*(?:(?:오전|오후)\s*)?\d{1,2}(?:시(?:\s*\d{1,2}분)?|:\d{2}))?\s*(?:까지|마감)`,
  String.raw`(?:(?:최소|최대|한도)\s*)?(?<![\d,.])\d[\d,]*(?:\.\d+)?(?:\s*(?:(?:조|억|천만|백만|만|천)\s*)?원|%)(?:\s*(?:이상|이하|초과|미만|이내|한도|향상|개선|절감|증가|감소|높인|줄인|단축))?`,
  String.raw`(?:\d+단계\s*)?(?:지원을?\s*받은|선정된|참여한)\s*(?:기업|기관|사업자)만`,
  String.raw`(?:[가-힣]{2,12}(?:은|는)\s*)?(?:인정되지\s*않습니다|필수입니다|제외됩니다|허용되지\s*않습니다|신청할\s*수\s*없습니다)`,
  String.raw`‘[^’\n]{2,36}’`,
].join('|'), 'gu')

export function insightParts(text: string) {
  const parts: { text: string; bold: boolean }[] = []
  let offset = 0
  let remaining = Math.min(3, Math.ceil(text.length / 100))
  for (const match of text.matchAll(insightPattern)) {
    const start = match.index
    if (start > offset) parts.push({ text: text.slice(offset, start), bold: false })
    parts.push({ text: match[0], bold: true })
    offset = start + match[0].length
    remaining -= 1
    if (!remaining) break
  }
  if (offset < text.length) parts.push({ text: text.slice(offset), bold: false })
  return parts
}

// The date field is authoritative. Free-form summaries never determine closure.
export function isApplicationExpired(analysis: DocumentAnalysis | null, now = Date.now()): boolean {
  if (!analysis) return false
  const saved = analysis.applicationDeadline?.trim() || analysis.proposal.preparation?.applicationDeadline?.trim()
  const urgency = analysis.opportunity?.dimensions.find(item => item.type === 'URGENCY')?.reason ?? ''
  const legacy = urgency.match(/신청 마감일은\s*(.+?)(?:이며|입니다|까지)/u)?.[1]
  const deadline = parseApplicationDeadline(saved || legacy || '')
  return deadline !== null && now >= deadline
}

export function parseApplicationDeadline(text: string): number | null {
  const pattern = /(20\d{2})\s*(?:[-./]|년)\s*(\d{1,2})\s*(?:[-./]|월)\s*(\d{1,2})(?!\d)(?:\s*일|\.)?(?:\s*\([^)]*\))?(?:[T\s]+(\d{1,2})\s*(?::|시)\s*(\d{2})?\s*분?)?/gu
  const dates = [...text.matchAll(pattern)]
  const range = /[~∼～]|부터/u.test(text)
  if (!dates.length || dates.length > 2 || (dates.length === 2 && !range)) return null
  if (range && dates.length === 1) return null // A yearless range end is ambiguous.
  const match = dates.at(-1)!
  const [year, month, day] = match.slice(1, 4).map(Number)
  const check = new Date(Date.UTC(year, month - 1, day))
  if (check.getUTCFullYear() !== year || check.getUTCMonth() !== month - 1 || check.getUTCDate() !== day) return null
  if (match[4] === undefined) return Date.UTC(year, month - 1, day + 1) - 9 * 3600_000
  const hour = Number(match[4]), minute = Number(match[5] ?? 0)
  if (hour > 23 || minute > 59) return null
  return Date.UTC(year, month - 1, day, hour, minute) - 9 * 3600_000
}

export function normalizeLegalNarrative(text: string): string {
  let value = companyWording(text.trim())
  const endings: Array<[string, string]> = [
    ['아니다', '아닙니다'], ['있다', '있습니다'], ['없다', '없습니다'],
    ['한다', '합니다'], ['된다', '됩니다'], ['하다', '합니다'], ['이다', '입니다'],
    ['다르다', '다릅니다'], ['따른다', '따릅니다'], ['했다', '했습니다'],
  ]
  for (const [plain, polite] of endings) {
    value = value.replace(new RegExp(`${plain}(?=[.!?](?:\\s|$)|$)`, 'gu'), polite)
  }
  value = value.replace(/여부 확인(?=\.?$)/u, '여부를 확인할 필요가 있습니다')
    .replace(/확인 필요(?=\.?$)/u, '확인이 필요합니다')
    .replace(/확인(?=\.?$)/u, '확인이 필요합니다')
  if (/[가-힣]니다$/u.test(value)) value += '.'
  return value
}
