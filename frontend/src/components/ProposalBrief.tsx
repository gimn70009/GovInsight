import { type ReactNode, useEffect, useRef, useState } from 'react'
import {
  ChevronDown, ChevronsDownUp, ChevronsUpDown, ClipboardCheck, Clock3, Compass,
  Lightbulb, LoaderCircle, type LucideIcon, PenLine, ShieldAlert, Split, Users,
} from 'lucide-react'
import type { DocumentAnalysis, DocumentDetail, ProposalPlan } from '../api/types'
import { summaryValue } from '../utils/businessSummary'
import { capabilityText, companyCapabilities, contactLabel, proposalOutcome, proposalTitle, splitProposalRoles } from '../utils/companyCapabilities'
import { proposalReview } from '../utils/proposalReview'
import { agendaSentence, visibleMeetingAgenda } from '../utils/meetingAgenda'
import { companyWording, insightParts, proposalParts, strategyParts } from '../utils/noticePresentation'
import { Badge } from './ui'
import { BusinessTypeIllustration } from './BusinessTypeIllustration'
import './proposalBrief.css'

type Preparation = NonNullable<DocumentAnalysis['proposal']['preparation']>

type Passage = { text: string; phrases?: string[]; strategy?: 'summary' | 'action' }

function HighlightedText({ text, phrases, strategy }: Passage) {
  const prose = companyWording(text)
  const parts = phrases ? proposalParts(prose, phrases, strategy === 'summary' ? 2 : 1)
    : strategy ? strategyParts(prose, strategy) : insightParts(prose)
  return parts.map((part, index) => part.bold ? <strong className="brief-highlight" key={index}>{part.text}</strong> : part.text)
}

function Prose(props: Passage) {
  return <p><HighlightedText {...props} /></p>
}

function Panel({ icon: Icon, title, children }: {
  icon: LucideIcon; title: string; children: ReactNode
}) {
  return (
    <details className="analysis-panel brief-section">
      <summary className="analysis-heading">
        <h3><Icon aria-hidden="true" />{title}</h3>
        <ChevronDown className="brief-arrow" size={16} aria-hidden="true" />
      </summary>
      <div className="brief-body">{children}</div>
    </details>
  )
}

function ScheduleMemo({ due, expired }: { due: string; expired: boolean }) {
  // Preserve the saved wording and all exceptions for multi-track and amended notices.
  const lines = due.split(/\n+|(?<=다\.)\s+/u).map(line => line.trim()).filter(Boolean)
  const dateOnly = /^\d{4}[-./]\d{1,2}[-./]\d{1,2}$/u.test(due)
  return (
    <aside className="brief-memo" aria-label="신청 일정">
      <Clock3 size={17} aria-hidden="true" />
      <div>
        <h4>{expired ? '신청 일정 · 접수 종료' : dateOnly ? '신청 마감' : '신청 일정'}</h4>
        {lines.map((text, index) => <p key={index}>{text}</p>)}
      </div>
    </aside>
  )
}

function ActionStep({ index, title, detail, phrases, children }: {
  index: number; title: string; detail: string; phrases?: string[]; children: ReactNode
}) {
  return (
    <li>
      <span className="brief-number" aria-hidden="true">{String(index + 1).padStart(2, '0')}</span>
      <div>
        <h4>{title}</h4>
        <Prose text={detail} phrases={phrases} />
        {children}
      </div>
    </li>
  )
}

function ActionPlan({ preparation, deadline, expired, contacts, review }: {
  review: ReturnType<typeof proposalReview>
  preparation: Preparation; deadline?: string | null; expired: boolean
  contacts: ProposalPlan['roles']
}) {
  const { strategy } = preparation
  const phrases = strategy.keyPhrases
  const actions = strategy.decision !== 'NO_GO' ? review.actions : []
  const agenda = visibleMeetingAgenda(preparation.meetingAgenda, actions, strategy.decision === 'HOLD')
  const gaps = (strategy.criticalGaps ?? []).filter(item => item?.gap && item.nextAction
    && !preparation.meetingAgenda?.includes(item.gap) && !item.gap.startsWith('제출 여부 확인'))
  const due = summaryValue(deadline) ?? summaryValue(preparation.applicationDeadline)
  const hasPlan = Boolean(actions.length || gaps.length || contacts.length || due)
  if (!hasPlan && !agenda.length) return null
  const meetings = <ol className="meeting-agenda">{agenda.map(item =>
    <li key={item}><HighlightedText text={agendaSentence(item)} phrases={phrases?.agenda} /></li>)}</ol>
  if (!hasPlan) return (
    <Panel title="회의 안건" icon={ClipboardCheck}>{meetings}</Panel>
  )
  return (
    <Panel title="실행 계획" icon={ClipboardCheck}>
      {due && <ScheduleMemo due={due} expired={expired} />}
      {(actions.length > 0 || gaps.length > 0) && (
        <ol className="brief-actions" aria-label="우선순위별 준비할 일">
          {actions.length > 0 ? actions.map((action, index) => (
            <ActionStep key={index} index={index} title={action.title} detail={action.detail} phrases={phrases?.actions}>
              {action.criterion && <div className="brief-reference"><b>판단 기준</b><Prose text={action.criterion} /></div>}
              <div className="brief-result">
                <b><span className="brief-sr">담당 제안 </span>{action.suggestedOwner}</b>
                {action.completionCriterion && <div><span className="brief-sr">완료 기준 </span><Prose text={action.completionCriterion} phrases={phrases?.actions} /></div>}
              </div>
            </ActionStep>
          )) : gaps.map((item, index) => (
            <ActionStep key={index} index={index} title={item.gap} detail={item.nextAction}>
              {!expired && item.targetDate && <small>권장 목표일 {item.targetDate}</small>}
            </ActionStep>
          ))}
        </ol>
      )}
      {contacts.map((contact, index) => <div className="brief-row brief-contact" key={index}>
        <div><h4>{contactLabel(contact)}</h4><Prose text={contact.participant} /></div>
        <div><Prose text={contact.responsibility} phrases={phrases?.roles} />
          {contact.discussion !== contact.responsibility && <Prose text={contact.discussion} phrases={phrases?.roles} />}
        </div>
      </div>)}
      {agenda.length > 0 && <details id="proposal-agenda">
        <summary>회의 안건 <ChevronDown size={15} /></summary>
        {meetings}
      </details>}
    </Panel>
  )
}

export function ProposalSpinner() {
  return (
    <div className="brief-progress" role="status" aria-label="사업 제안 분석 중">
      <LoaderCircle aria-hidden="true" size={26} />
    </div>
  )
}

function ProposalFitNotice({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="brief-fit-notice" aria-labelledby="brief-fit-title">
      <div>
        <h3 id="brief-fit-title">{title}</h3>
        {children}
      </div>
      <svg viewBox="0 0 135 94" fill="none" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">
        <ellipse cx="70" cy="83" rx="55" ry="5" fill="#e3efff" />
        <g stroke="#80aaff" strokeWidth="1.45">
          <path d="M6 59h16m-10 6h15m79-52v9m-4.5-4.5h9M14 29v8m-4-4h8M118 40h10m-5-5v10" />
          <circle cx="26" cy="15" r="2.5" /><circle cx="125" cy="68" r="2" />
        </g>
        <rect transform="rotate(-10 57 46)" x="31" y="16" width="48" height="62" rx="6" stroke="#80aaff" strokeWidth="1.5" fill="#e3efff" />
        <path d="M48 10h31l14 14v49q0 6-6 6H48q-6 0-6-6V16q0-6 6-6Z" fill="#fff" stroke="currentColor" strokeWidth="1.8" />
        <path d="M79 10v10q0 4 4 4h10" stroke="currentColor" strokeWidth="1.8" fill="#e3efff" />
        <path d="M53 27h14" stroke="currentColor" strokeWidth="3.4" />
        <path d="M53 38h28M53 46h20M53 54h15M53 62h11" stroke="#c6ddff" strokeWidth="3" />
        <path d="m99 68 14 14" stroke="currentColor" strokeWidth="7" />
        <path d="m99 68 14 14" stroke="#80aaff" strokeWidth="3" />
        <circle cx="88" cy="57" r="18" fill="#f2f7ff" stroke="currentColor" strokeWidth="2.2" />
        <circle cx="88" cy="57" r="14" fill="#fff" />
        <path d="M88 55v10" stroke="currentColor" strokeWidth="3" />
        <circle cx="88" cy="49.5" r="1.9" fill="currentColor" />
      </svg>
    </section>
  )
}

export function ProposalPreview({ analysis, pending, refreshing, error, onGenerate }: {
  analysis: DocumentAnalysis; pending: boolean; refreshing: boolean
  error: string; onGenerate: () => void
}) {
  const { proposal } = analysis
  const fit = analysis.opportunity?.dimensions.find(item => item.type === 'COMPANY_FIT')?.score
  const interrupted = proposal.draftStatus === 'GENERATING'
    ? '사업 제안 준비가 종료되었지만 결과를 저장하지 못했습니다. 원문을 확인하거나 다시 모니터링해 주세요.'
    : null
  if (fit != null && fit < 60) {
    if (pending) return <ProposalSpinner />
    if (fit < 40) return (
      <ProposalFitNotice title="이 공고는 사업 제안을 생성하지 않습니다">
        <p>우리 회사와의 적합도가 <strong>40점 미만</strong>입니다.<br />
          점수와 평가 근거는 <strong>공고 분석</strong> 탭에서 확인할 수 있습니다.</p>
      </ProposalFitNotice>
    )
    return (
      <ProposalFitNotice title={refreshing ? '공고 분석이 끝나면 사업 제안 생성 여부를 확인할 수 있습니다' : '필요할 때 사업 제안을 생성할 수 있습니다'}>
        <p>우리 회사와의 적합도는 <strong>{fit}점</strong>입니다. 평가 근거는 <strong>공고 분석</strong> 탭에서 확인할 수 있습니다.</p>
        {(error || interrupted) && <p role="alert">{error || interrupted}</p>}
        {!refreshing && <button className="button button--primary" onClick={onGenerate} type="button">사업 제안 생성</button>}
      </ProposalFitNotice>
    )
  }
  const sections = proposal.sections.filter(section => section.body.trim())
  const reason = interrupted ?? (proposal.draftReason.includes('61점')
    ? '이전 분석에는 사업 제안이 없습니다. 재분석하면 새 기준이 적용됩니다.'
    : companyWording(proposal.draftReason))
  return (
    <section className="detail-section proposal-draft-panel">
      <div className="proposal-preparation brief brief-preview">
        {sections.length > 0 && <section className="analysis-panel">
          <header className="analysis-heading"><h3><Compass aria-hidden="true" />우리 회사가 검토할 내용</h3>
            <Badge tone="info">공고 분석</Badge>
          </header>
          <div className="brief-body">{sections.map((section, index) => <div className="brief-row" key={index}>
            <h4>{section.title}</h4><div>{section.body.split(/\n+/).filter(Boolean).map((text, i) => <Prose key={i} text={text} />)}</div>
          </div>)}</div>
        </section>}
        {pending ? <ProposalSpinner /> : <section className="analysis-panel brief-choice">
          <div className="brief-body">
            <p className="proposal-draft-empty">{reason}</p>
            {error && <p role="alert">{error}</p>}
          </div>
        </section>}
      </div>
    </section>
  )
}

export function ProposalBrief({ preparation, advisory, active, deadline, expired, businessType, keyPoints }: {
  keyPoints?: string[]
  advisory?: boolean; preparation: Preparation; active: boolean; deadline?: string | null; expired: boolean
  businessType: DocumentDetail['businessType']
}) {
  const { strategy } = preparation
  const { decision } = strategy
  const phrases = strategy.keyPhrases
  const plan = decision && decision !== 'NO_GO' ? strategy.plan : null
  const capabilities = companyCapabilities(strategy.capabilityMatches)
  const { participants: roles, contacts } = splitProposalRoles(plan?.roles)
  const writing = plan?.writing ?? []
  const steps = plan?.steps ?? []
  const outcome = proposalOutcome(plan?.outcome)
  const idea = plan?.goal && strategy.recommendedProject
  const illustration = businessType?.status === 'CLASSIFIED' ? businessType.code : businessType?.noticeNature?.code
  const review = proposalReview(preparation, keyPoints)
  const { criteria } = review
  const required = criteria.filter(item => item.type === 'OFFICIAL_REQUIREMENT')
  const suggested = criteria.filter(item => item.type === 'INTERNAL_RECOMMENDATION')
  const root = useRef<HTMLDivElement>(null)
  const [allOpen, setAllOpen] = useState(false)
  useEffect(() => {
    if (!active) return
    const el = root.current!
    const sync = () => setAllOpen(!el.querySelector(':scope > details:not([open])'))
    sync()
    el.addEventListener('toggle', sync, true)
    return () => el.removeEventListener('toggle', sync, true)
  }, [active, preparation])

  return (
    <div className="proposal-preparation brief" hidden={!active} ref={root}>
      <div className="brief-toolbar">
        <span>{expired ? '접수가 종료된 공고의 제안입니다.' : advisory ? '직접 신청과 구분해 검토할 사업 활용 방향입니다.' : '공고와 우리 회사 정보를 바탕으로 작성한 제안입니다.'}</span>
        <button type="button" onClick={() => {
          root.current?.querySelectorAll<HTMLDetailsElement>(':scope > details').forEach(panel => { panel.open = !allOpen })
        }}>
          {allOpen ? <ChevronsDownUp size={15} /> : <ChevronsUpDown size={15} />}
          {allOpen ? '전체 접기' : '전체 펼치기'}
        </button>
      </div>
      <section id="proposal-strategy" className="analysis-panel">
        <header className="analysis-heading">
          <h3><Compass aria-hidden="true" />제안 전략 한 장</h3><Badge tone="info">AI 제안</Badge>
        </header>
        <div className="brief-body brief-intro">
          <div className="brief-summary">
            {decision && !idea && strategy.recommendedProject && <h4>
              {strategy.decision === 'HOLD' ? '과제 확정 조건' : strategy.decision === 'NO_GO' ? '재검토 조건' : '추천 과제'}
              <strong>{companyWording(proposalTitle(strategy.recommendedProject))}</strong>
            </h4>}
            {decision ? strategy.decisionReason && <Prose text={strategy.decisionReason} strategy="summary" phrases={phrases?.strategy} />
              : <p>이전 분석에는 참여 판단 정보가 없습니다. 새로 분석하면 참여 전략을 확인할 수 있습니다.</p>}
          </div>
          {decision && <div className="brief-split">
            {strategy.recommendedParticipation && <div><h4><Users size={16} />추천 참여 방식</h4>
              <Prose text={strategy.recommendedParticipation} strategy="action" phrases={phrases?.strategy} /></div>}
            {strategy.alternativeParticipation && <div className="brief-alternative"><h4><Split size={16} />조건 미충족 시 대안</h4>
              <Prose text={strategy.alternativeParticipation} strategy="action" phrases={phrases?.strategy} /></div>}
          </div>}
        </div>
      </section>
      {active && idea && plan?.goal && (
        <Panel icon={Lightbulb} title={advisory ? '추천 활용 아이템' : '추천 사업 아이템'}>
          <div className="brief-idea">
            <div className="brief-product">
              <div><h4>{companyWording(proposalTitle(idea))}</h4><Prose text={plan.goal} phrases={phrases?.idea} /></div>
              {illustration && <BusinessTypeIllustration code={illustration} />}
            </div>
            {steps.length > 0 && <div className="brief-flow">
              {steps.map((step, index) => <div key={index}>
                <h4><span className="brief-number">0{index + 1}</span>{step.title}</h4><Prose text={step.detail} phrases={phrases?.idea} />
              </div>)}
            </div>}
            {outcome && <div className="brief-outcome"><b>활용 방향</b><Prose text={outcome} phrases={phrases?.idea} /></div>}
          </div>
        </Panel>
      )}
      {roles.length > 0 && (
        <Panel icon={Users} title="참여 방식과 협력 구조">
          <div className="brief-roles">
            <div className="brief-row brief-columns"><span>참여 주체</span><span>역할과 산출물</span><span>협의할 사항</span></div>
            {roles.map((role, index) => <div className="brief-row" key={index}>
              <h4>{role.participant}</h4><Prose text={role.responsibility} phrases={phrases?.roles} />
              <span><b className="brief-mobile">협의 사항 </b><HighlightedText text={role.discussion} phrases={phrases?.roles} /></span>
            </div>)}
          </div>
        </Panel>
      )}
      {(capabilities.length > 0 || writing.length > 0) && (
        <Panel icon={PenLine} title={advisory ? '회사 역량과 활용 자료' : '제안서 작성 전략'}>
          {capabilities.map(item => {
            const { label, text } = capabilityText(item)
            return <div key={item.companyEvidenceId} className="brief-row brief-writing brief-case">
              <div><h4>{label}</h4><Prose text={text} /></div>
              <div><h4>공고 활용 방향</h4><Prose text={item.strategicInterpretation} phrases={phrases?.materials} /></div>
            </div>
          })}
          {writing.map((point, index) => <div className="brief-row brief-writing" key={index}>
            <h4>{point.title}</h4>
            <div>
              <Prose text={point.detail} phrases={phrases?.materials} />
              {point.evaluationCriterion && (
                <small className="brief-criterion"><b>공고 평가항목</b> <span>{point.evaluationCriterion}</span></small>
              )}
            </div>
          </div>)}
        </Panel>
      )}
      <ActionPlan review={review} preparation={preparation} deadline={deadline} expired={expired} contacts={contacts} />
      {(required.length > 0 || suggested.length > 0) && (
        <Panel icon={ShieldAlert} title={advisory ? '검토 중단 기준' : '지원 중단 기준'}>
          {[required, suggested].map((group, index) => group.length > 0 && (
            <div className="brief-row brief-stop" key={index}>
              <Badge tone={index ? 'info' : 'warning'}>{index ? 'AI 권장 기준' : '공고 필수조건'}</Badge>
              <div>{group.map((item, i) => <div key={i}>
                <h4><HighlightedText text={item.condition} phrases={phrases?.stops} /></h4>
                <Prose text={item.rationale} phrases={phrases?.stops} />
              </div>)}</div>
            </div>
          ))}
        </Panel>
      )}
    </div>
  )
}
