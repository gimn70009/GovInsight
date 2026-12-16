import { SectionStatus } from './SectionStatus'
import { useId, useState } from 'react'
import { Award, BadgeCheck, BriefcaseBusiness, Building2, CalendarDays, ChartNoAxesCombined, ChevronDown, ClipboardCheck, ExternalLink, Factory, FileText, Info, Landmark, Layers, TriangleAlert, TrendingUp, UsersRound } from 'lucide-react'
import type { DocumentDetail, ParticipationRule, ParticipationCriterionEntry } from '../api/types'
import { evidenceAttachment } from '../utils/businessSummary'
import { companyParticipationRows, companyParticipationGuidance, companyParticipationExclusions, companyConditionSourceKey, companyConditionPresentation, companyConditionScope, companyConditionAppliesTo, activeCompanyConditionProgram } from '../utils/companyParticipation'
import { conditionDetailLines } from '../utils/conditionDetailLines'
import './ParticipationConditions.css'

type RuleSource = ParticipationRule['sources'][number]

const sourceKey = companyConditionSourceKey

function sourceName(source: RuleSource) {
  return source.origin === 'NOTICE_BODY' ? '공고 본문' : source.attachmentName || '첨부 문서'
}

function sourceSection(source: RuleSource) {
  return source.sectionTitle?.replace('[자격 확인서] ', '')
    .replace('[확인서 적용 예외] ', '공고 적용 예외 · ')
}

function RuleEvidence({ item, detail }: { item: Pick<ParticipationRule, 'sources'>; detail: DocumentDetail }) {
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const id = useId()
  // Keep distinct originals, including conflicting text; only remove exact duplicate citations.
  const sources = [...new Map(item.sources.filter(source => source.excerpt?.trim())
    .map(source => [sourceKey(source), source])).values()]
  const selectedIndex = Math.max(0, sources.findIndex(source => sourceKey(source) === selectedKey))
  const source = sources[selectedIndex]
  if (!source) return null
  const file = evidenceAttachment({ source }, detail.attachments)
  return <div className="business-summary__document-source participation-guide__source">
    {sources.length > 1 ? <div className="participation-guide__source-selector">
      <label htmlFor={id}>원문 선택</label>
      <select id={id} value={selectedIndex} title={sourceName(source)}
        onChange={event => setSelectedKey(sourceKey(sources[Number(event.target.value)]))}>
        {sources.map((value, index) => <option key={sourceKey(value)} value={index}>
          {index + 1}. {[sourceName(value), sourceSection(value), value.location].filter(Boolean).join(' · ')}
        </option>)}
      </select>
    </div> : <span>{sourceName(source)}</span>}
    <small>{[sourceSection(source), source.location].filter(Boolean).join(' · ')}</small>
    <blockquote key={sourceKey(source)} tabIndex={0} aria-label="선택한 원문 근거">{source.excerpt}</blockquote>
    {file && <a href={file.downloadUrl} target="_blank" rel="noreferrer">근거 문서 열기<ExternalLink size={12} aria-hidden="true" /></a>}
  </div>
}

function EvidencePanel({ item, detail, defaultOpen }: {
  item: ParticipationRule; detail: DocumentDetail; defaultOpen: boolean
}) {
  const [open, setOpen] = useState(defaultOpen)
  const id = useId()
  return <div className="participation-guide__evidence-panel">
    <button type="button" className="participation-guide__source-toggle"
      aria-expanded={open} aria-controls={id} onClick={() => setOpen(value => !value)}>
      <FileText size={16} aria-hidden="true" />
      <span>원문 근거</span>
      <span className="participation-guide__source-action">{open ? '접기' : '펼치기'}<ChevronDown size={15} aria-hidden="true" /></span>
    </button>
    <div id={id} hidden={!open} className="participation-guide__evidence-content">
      {open && <RuleEvidence item={item} detail={detail} />}
    </div>
  </div>
}

type ConditionPresentation = ReturnType<typeof companyConditionPresentation>

const criterionIcons = {
  BUSINESS_FORM: Building2,
  BUSINESS_AGE: CalendarDays,
  REVENUE: TrendingUp,
  IP: BadgeCheck,
  SECTOR: Factory,
  EXPERIENCE: BriefcaseBusiness,
  CREDIT: Landmark,
}

const shortcutIcons = {
  ...criterionIcons,
  BUSINESS_FORM: UsersRound,
  REVENUE: ChartNoAxesCombined,
  SECTOR: Layers,
  EXPERIENCE: Award,
}

function PartialEligibilityNotice() {
  return <div className="participation-guide__notice" role="note">
    <Info size={18} fill="#df8b11" color="#fff" aria-hidden="true" />
    <p>일부 신청 조건이 빠졌을 수 있으니 <strong>공고 원문도 확인해 주세요.</strong></p>
    <svg className="participation-guide__notice-art" width="79" height="46" viewBox="0 0 84 48" aria-hidden="true"
      fill="none" stroke="#eab25e" strokeWidth="1.55" strokeLinecap="round" strokeLinejoin="round">
      <path d="M6 32c9 4 14-4 17-9" strokeDasharray="2 4" />
      <g transform="rotate(11 43 23)">
        <path d="M31 6h17l8 8v24H31a3 3 0 0 1-3-3V9a3 3 0 0 1 3-3Z" fill="#fff" />
        <path d="M48 6v8h8M34 17h9m-9 5h12m-12 5h7" />
      </g>
      <circle cx="53" cy="29" r="8.3" fill="#fff8ec" strokeWidth="2" />
      <path d="m59 35 6 6" strokeWidth="3" />
      <path d="M49 28q.6-2.6 3.4-3.1M67 10v6m-3-3h6M18 10v4m-2-2h4" />
    </svg>
  </div>
}

function ConditionContext({ condition }: { condition: ConditionPresentation }) {
  if (!condition.scope) return null
  return <span className="participation-guide__context participation-guide__business-context">
    <span className="participation-guide__context-label">적용 사업</span>
    <span className="participation-guide__program">
      {condition.scope.split(' / ').map((path, index) => <span className="participation-guide__program-path" key={path}>
        {index > 0 && <span aria-hidden="true"> / </span>}
        {path === '공통' ? '전체 사업 공통' : path}
      </span>)}
    </span>
  </span>
}

function Rule({ entry, detail, label, condition, number, kind }: {
  entry: ParticipationCriterionEntry; detail: DocumentDetail; label: string; condition: ConditionPresentation
  number?: number; kind: 'mandatory' | 'preference' | 'exclusion' | 'guidance'
}) {
  const item = entry.rule
  const [open, setOpen] = useState(false)
  const id = useId()
  const hasEvidence = item.sources.some(source => source.excerpt?.trim())
  const hasNotes = condition.notes.length > 0
  const expandable = hasNotes || hasEvidence
  const kindLabel = kind === 'guidance' ? '접수 준비' : kind === 'exclusion' ? '지원 제외' : kind === 'preference' ? '우대' : '신청 요건'
  const content = <>
    {number != null && <span className="participation-guide__number" aria-hidden="true">{number}</span>}
    <span className="participation-guide__copy">
      <span className="participation-guide__meta">
        <span className={`participation-guide__kind-badge participation-guide__kind-badge--${kind}`}>{kindLabel}</span>
        <ConditionContext condition={condition} />
        {condition.audience && <span className="participation-guide__context participation-guide__applicant">
          <span className="participation-guide__context-label">신청 구분</span>
          <span className="participation-guide__audience">{condition.audience}</span>
        </span>}
      </span>
      <span className="participation-guide__main">{condition.sentence}</span>
    </span>
    {expandable && <span className="participation-guide__reveal" aria-hidden="true">
      <span>{open ? '접기' : hasNotes ? '상세' : '원문'}</span><ChevronDown size={16} />
    </span>}
  </>
  const className = `participation-guide__condition${number == null ? ' participation-guide__condition--single' : ''}`
  return <div className="participation-guide__rule" data-condition-kind={kind}>
    {expandable ? <button type="button" className={`${className} participation-guide__condition-toggle`}
      aria-label={`${label}: ${condition.sentence} 상세 ${open ? '접기' : '보기'}${hasNotes ? `, 세부 설명 ${condition.notes.length}개` : ''}`}
      aria-expanded={open} aria-controls={id} onClick={() => setOpen(value => !value)}>
      {content}
    </button> : <div className={className}>{content}</div>}
    {expandable && <div id={id} hidden={!open} className={`participation-guide__details${number != null ? " participation-guide__details--numbered" : ""}`}>
      {hasNotes && <div className="participation-guide__notes">
        <strong className="participation-guide__notes-heading">세부 설명</strong>
        <ul>{condition.notes.map((note, index) => <li key={index}>
          <span className="participation-guide__note-copy">{conditionDetailLines(note).map((line, lineIndex) =>
            <span className="participation-guide__note-line" key={lineIndex}>{line}</span>)}</span>
        </li>)}</ul>
      </div>}
      {open && hasEvidence && <EvidencePanel item={item} detail={detail} defaultOpen={!hasNotes} />}
    </div>}
  </div>
}

export function ParticipationConditions({ detail }: { detail: DocumentDetail }) {
  const rows = companyParticipationRows(detail.participationGuide)
  const allRows = [...rows.filter(row => row.code === 'BUSINESS_FORM'), ...rows.filter(row => row.code !== 'BUSINESS_FORM')]
    .filter(row => row.mandatory.length || row.preference.length)
  const guidance = companyParticipationGuidance(detail.participationGuide)
  const exclusions = companyParticipationExclusions(detail.participationGuide)
  const allEntries = [...allRows.flatMap(row => [...row.mandatory, ...row.preference]), ...exclusions]
  const programs = [...new Set(allEntries.flatMap(entry => companyConditionScope(entry)?.split(' / ') ?? []))]
    .filter(value => value !== '공통' && !value.endsWith(' · 공통'))
  const canFilter = programs.length >= 2 && allEntries.length >= 8
  const [programSelection, setProgramSelection] = useState({ detectionId: detail.detectionId, program: '' })
  const activeProgram = activeCompanyConditionProgram(programSelection, detail.detectionId, programs, allEntries.length)
  const selectProgram = (program: string) => setProgramSelection({ detectionId: detail.detectionId, program })
  const visibleRows = allRows.map(row => ({ ...row,
    mandatory: row.mandatory.filter(entry => companyConditionAppliesTo(entry, activeProgram)),
    preference: row.preference.filter(entry => companyConditionAppliesTo(entry, activeProgram)),
  })).filter(row => row.mandatory.length || row.preference.length)
  const visibleExclusions = exclusions.filter(entry => companyConditionAppliesTo(entry, activeProgram))
  const visibleCount = visibleExclusions.length + visibleRows.reduce((sum, row) => sum + row.mandatory.length + row.preference.length, 0)
  const filterId = useId()
  const headingId = useId()
  const status = detail.participationGuide?.rewriteStatus
  const pending = status === 'PENDING'
  return <section className="business-summary__card participation-guide" aria-labelledby={headingId}>
    <header className="business-summary__heading">
      <span className="business-summary__heading-icon" aria-hidden="true"><ClipboardCheck size={22} /></span>
      <div className="business-summary__heading-text"><h3 id={headingId}>신청 자격</h3>
        <p>신청 주체와 업력·매출·수출·인증·업종·실적·신용 요건을 확인하세요.</p>
      </div>
    </header>
    <div className="business-summary__section-body">
      {pending && <SectionStatus state="loading" compact={visibleCount > 0}
        title="신청 자격을 확인하고 있습니다" description="확인이 끝나면 자동으로 반영됩니다." />}
      {status === 'PARTIAL' && <PartialEligibilityNotice />}
      {visibleCount > 0 ? <>
        {canFilter && <div className="participation-guide__filter">
          <label htmlFor={filterId}>해당 사업</label>
          <select id={filterId} value={activeProgram} onChange={event => selectProgram(event.target.value)}>
            <option value="">전체 사업</option>
            {programs.map(program => <option key={program} value={program}>{program}</option>)}
          </select>
        </div>}
        {visibleRows.length >= 4 && <nav className="participation-guide__index" aria-label="신청 자격 항목 바로가기">
          {visibleRows.map(row => {
            const Icon = shortcutIcons[row.code]
            const targetId = `${headingId}-${row.code}`
            return <a key={row.code} href={`#${targetId}`} onClick={event => {
              event.preventDefault()
              const target = document.getElementById(targetId)
              target?.scrollIntoView({ block: 'start' })
              target?.focus({ preventScroll: true })
            }}>
              <span className="participation-guide__index-icon" data-icon={row.code} aria-hidden="true"><Icon size={18} /></span>
              {row.label}
            </a>
          })}
        </nav>}
        <div className="participation-guide__groups">
          {visibleRows.map(row => {
            const conditions = [...row.mandatory, ...row.preference]
            const Icon = criterionIcons[row.code]
            const groupId = `${headingId}-${row.code}`
            return <section key={row.code} data-criterion={row.code} id={groupId} tabIndex={-1}
              className="participation-guide__group" aria-labelledby={`${groupId}-title`}>
              <header className="participation-guide__group-heading">
                <Icon size={18} aria-hidden="true" />
                <h4 id={`${groupId}-title`}>{row.label}</h4>
                <span className="participation-guide__group-count">조건 {conditions.length}개</span>
              </header>
              <ol className="participation-guide__conditions">
                {conditions.map((entry, index) => {
                  const condition = companyConditionPresentation(entry)
                  const kind = entry.rule.section === 'PREFERENCE' ? 'preference' : 'mandatory'
                  return <li key={JSON.stringify([detail.detectionId, entry.rule.scope, entry.rule.audience, entry.rule.text, index])}>
                    <Rule entry={entry} detail={detail} condition={condition} kind={kind}
                      number={conditions.length > 1 ? index + 1 : undefined} label={`${row.label} ${index + 1}번 조건`} />
                  </li>
                })}
              </ol>
            </section>
          })}
          {visibleExclusions.length > 0 && <section className="participation-guide__group participation-guide__exclusions"
            aria-labelledby={`${headingId}-exclusions`}>
            <header className="participation-guide__group-heading">
              <TriangleAlert size={18} aria-hidden="true" />
              <h4 id={`${headingId}-exclusions`}>지원 제외 대상</h4>
              <span className="participation-guide__group-count">{visibleExclusions.length}개</span>
            </header>
            <ol className="participation-guide__conditions">
              {visibleExclusions.map((entry, index) => <li key={JSON.stringify([detail.detectionId, entry.rule.scope, entry.rule.text, index])}>
                <Rule entry={entry} detail={detail} condition={companyConditionPresentation(entry)}
                  kind="exclusion" number={visibleExclusions.length > 1 ? index + 1 : undefined}
                  label={`지원 제외 ${index + 1}번 조건`} />
              </li>)}
            </ol>
          </section>}
        </div>
      </> : !pending && <SectionStatus state={status === 'UNAVAILABLE' ? 'unavailable' : 'empty'}
        title={status === 'UNAVAILABLE' ? '신청 자격 확인을 완료하지 못했습니다' : '신청 자격은 원문에서 확인해 주세요'}
        description={status === 'UNAVAILABLE' ? '공고 원문에서 지원 대상과 신청 요건을 확인해 주세요.' : '정리된 신청 조건을 찾지 못했습니다.'} />}
      {guidance.length > 0 && <section className="participation-guide__group participation-guide__application-guidance"
        aria-labelledby={`${headingId}-guidance`}>
        <header className="participation-guide__group-heading">
          <FileText size={18} aria-hidden="true" /><h4 id={`${headingId}-guidance`}>접수 준비 안내</h4>
        </header>
        <ul className="participation-guide__conditions">
          {guidance.map((entry, index) => <li key={index}>
            <Rule entry={entry} detail={detail} condition={companyConditionPresentation(entry)}
              kind="guidance" label={`접수 준비 ${index + 1}번 안내`} />
          </li>)}
        </ul>
      </section>}
    </div>
  </section>
}
