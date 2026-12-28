import type { SubmissionDocument, SubmissionGuide } from '../api/types'

type Note = SubmissionGuide['notes'][number]
const key = (value: string) => value.normalize('NFKC').replace(/\s+/gu, '')
const cleanNote = (value: string) => value.trim().replace(/^[*※◦•]+\s*/u, '')
export const submissionNoteKey = (value: string) => key(cleanNote(value).replace(/[.。]$/u, ''))

// Preserve the supplied order and evidence. Scope matching is only for suppressing
// repeated conditions in the table, never for deciding which notes the reader sees.
export function submissionNoteGroups(documents: SubmissionDocument[], notes: Note[] = []) {
  const visible: Note[] = []
  const common: Note[] = []
  const byDocument: Note[][] = documents.map(() => [])
  for (const note of notes) {
    if (!cleanNote(note.text) || !note.source?.excerpt?.trim() || note.source.sectionTitle === '제출서류 표 확인 필요') continue
    visible.push(note)
    if (!note.appliesTo?.trim()) {
      common.push(note)
      continue
    }
    const scope = key(note.appliesTo)
    let matches = documents.flatMap((item, index) => {
      const names = [item.title, ...(item.documentNames ?? [])]
      const scopes = [...names, ...names.map(name => `${name} · ${item.appliesTo ?? ''}`)]
      const sameFile = item.source?.origin === note.source?.origin
        && (item.source?.attachmentName ?? null) === (note.source?.attachmentName ?? null)
      return sameFile && scopes.some(name => key(name) === scope) ? [index] : []
    })
    if (matches.length > 1 && note.source.location) {
      const located = matches.filter(index => documents[index].source?.location === note.source?.location)
      if (located.length > 0) matches = located
    }
    // Equal document names in different stages/tables must not borrow each other's instructions.
    if (matches.length > 1) {
      const quote = key(note.source.excerpt)
      matches = matches.filter(index => {
        const rowQuote = key(documents[index].source?.excerpt ?? '')
        return rowQuote.length > 0 && (quote.includes(rowQuote) || rowQuote.includes(quote))
      })
    }
    for (const index of matches) byDocument[index].push(note)
  }
  return { visible, common, byDocument }
}

export function submissionNoteText(note: Note) {
  const text = cleanNote(note.text)
  const scope = note.appliesTo?.trim()
  return scope && !key(text).startsWith(key(scope)) ? `${scope} · ${text}` : text
}

// Only decorate literal spans. Never rewrite the supplied terms or the quoted source.
const emphasisPatterns = [
  /(?:(?:최대|최소|각)\s*)?\d+(?:[.,]\d+)*\s*(?:개월|일|년|명|인|부|매|쪽|페이지|MB|KB|GB|%)(?:\s*(?:이내|이상|이하|미만|초과))?/,
  /\b(?:PDF|HWPX?|DOCX?|XLSX?|PPTX?|ZIP|JPE?G|PNG)\b(?:\s*(?:파일|형식))?/,
  /(?:[가-힣]+\s+)?전원의?\s*(?:서명|동의|날인)|(?:자필|전자|대표자)\s*(?:서명|날인)/,
  /(?:제출|발급|접수)\s*(?:면제|불가|필수)/,
  /(?:[가-힣]+[을를]\s+)?(?:[가-힣]+하거나\s+)?[가-힣]+할 수 없(?:어요|습니다)/,
  /[가-힣]+\s+(?:목록|명단|내역)\s*(?:과|및|·)\s*[가-힣]+(?:자료|서)/,
].map(pattern => pattern.source).join('|')

const emphasis = new RegExp(`(${emphasisPatterns})`, 'iu')
const conditionEmphasis = new RegExp(`(자유양식|지정 양식|^.+?(?=[이가] 제출합니다\\.$)|${emphasisPatterns})`, 'iu')

export function submissionNoteParts(text: string) {
  return text.split(emphasis)
}

export function submissionConditionParts(text: string) {
  return text.split(conditionEmphasis)
}
