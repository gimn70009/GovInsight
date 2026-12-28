import { Lightbulb, List, Sparkles } from 'lucide-react'
import type { DocumentAnalysis, DocumentDetail } from '../../api/types'
import { Badge } from '../ui'
import { getChangeImpact } from '../../utils/documentPresentation'
import { companyWording, insightParts } from '../../utils/noticePresentation'
import { AnalysisHeading } from './DocumentAnalysisUI'
import { OpportunityScore } from './OpportunityScore'

const eligibility = {
  ELIGIBLE: ['지원 가능', 'success'],
  INELIGIBLE: ['지원 불가능', 'danger'],
  REVIEW_REQUIRED: ['추가 검토 필요', 'warning'],
} as const

interface DocumentAnalysisTabProps {
  detail: DocumentDetail
  analysis: DocumentAnalysis
  applicationExpired: boolean
}

export function DocumentAnalysisTab({ detail, analysis, applicationExpired }: DocumentAnalysisTabProps) {
  const eligible = analysis.proposal.documentType === 'GENERAL_NOTICE'
    ? ['신청 대상 아님', 'neutral'] as const
    : applicationExpired ? eligibility.INELIGIBLE : eligibility[analysis.eligibility]
  const changeImpact = getChangeImpact(detail, analysis.favorableOrNot)
  const proposalSections = (analysis.proposal.sections ?? [])
    .filter((section) => !['공고 해석', '현재 정보로 확인되지 않은 부분'].includes(section.title))
  const insightTitles = ['우리 회사와 연결되는 부분', '이 공고에서 중요하게 볼 점']
  const hasNoticeInsights = proposalSections.length === 2
    && proposalSections.every((section, index) => section.title === insightTitles[index])

  return (
    <>
      <section className="analysis-panel analysis-hero">
        <AnalysisHeading icon={Sparkles} title="이 문서, 이렇게 이해하면 돼요" />
        <div className="summary-text">
          {companyWording(analysis.summary).split(/(?:\r?\n[ \t]*){2,}/u)
            .map(paragraph => paragraph.trim()).filter(Boolean)
            .map((paragraph, paragraphIndex) => <p key={paragraphIndex}>{paragraph}</p>)}
        </div>
      </section>
      <section className="analysis-panel">
        <AnalysisHeading icon={List} title="핵심 내용" />
        <ol className="key-points">
          {analysis.keyPoints.map((point, index) => <li key={`${point}-${index}`}><span>{index + 1}</span><p>{companyWording(point)}</p></li>)}
        </ol>
      </section>
      <section className="analysis-panel opportunity-card">
        {analysis.opportunity && <OpportunityScore opportunity={analysis.opportunity} />}
        <div className="insight-grid">
          <section className="insight-card">
            <h4>지원 가능성 <Badge tone={eligible[1]}>{eligible[0]}</Badge></h4>
            <p>우리 회사 정보와 공고의 신청 조건을 비교했어요.</p>
          </section>
          <section className="insight-card">
            <h4>변경 영향 <Badge tone={changeImpact.tone}>{changeImpact.label}</Badge></h4>
            <p>{changeImpact.description}</p>
          </section>
        </div>
      </section>
      <section className="analysis-panel notice-insights">
        <AnalysisHeading icon={Lightbulb} title="우리 회사가 주목할 공고 포인트" />
        <div className="notice-insights__body">
          {!hasNoticeInsights && <p className="notice-insights__legacy-note">이전에 생성된 분석 내용입니다. 새 공고 포인트는 다음 분석부터 제공됩니다.</p>}
          <div className="proposal-steps">
            {proposalSections.map((section, index) => (
              <article className="proposal-step" key={`${section.title}-${index}`}>
                <span>{index + 1}</span>
                <div>
                  <h4>{section.title}</h4>
                  {companyWording(section.body).split(/(?:\r?\n[ \t]*){2,}/u)
                    .map(paragraph => paragraph.trim()).filter(Boolean)
                    .map((paragraph, paragraphIndex) => (
                      <p key={paragraphIndex}>
                        {insightParts(paragraph).map((part, i) => part.bold
                          ? <strong key={i}>{part.text}</strong> : part.text)}
                      </p>
                    ))}
                </div>
              </article>
            ))}
          </div>
        </div>
      </section>
    </>
  )
}
