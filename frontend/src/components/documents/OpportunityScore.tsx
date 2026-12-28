import { useId, useState } from 'react'
import {
  Building2,
  ChartNoAxesCombined,
  ClipboardCheck,
  Gem,
  type LucideIcon,
  Clock3,
  ChevronDown,
  Info,
} from 'lucide-react'
import type { DocumentAnalysis, OpportunityDimensionType } from '../../api/types'
import { Badge } from '../ui'
import { companyWording } from '../../utils/noticePresentation'
import { opportunityPriority } from '../../utils/documentPresentation'
import { AnalysisHeading } from './DocumentAnalysisUI'

const opportunityMetrics: { type: OpportunityDimensionType; label: string; icon: LucideIcon; weight: number }[] = [
  { type: 'COMPANY_FIT', label: '회사 적합도', icon: Building2, weight: 50 },
  { type: 'BUSINESS_VALUE', label: '사업 매력도', icon: Gem, weight: 20 },
  { type: 'FEASIBILITY', label: '실행 가능성', icon: ClipboardCheck, weight: 20 },
  { type: 'URGENCY', label: '긴급도', icon: Clock3, weight: 10 },
]

function opportunityExplanation(reason: string) {
  // Older analyses saved the scoring arithmetic as the final sentence.
  return companyWording(reason)
    .replace(/\s*세부 점수의 합은 \d+점이지만 (.+?) 실행 가능성을 \d+점으로 제한했습니다\.$/, ' $1 실행에 제약이 있습니다.')
    .replace(/\s*산업과 과업 중 일치 근거가 없는 항목이 있어 회사 적합도를 \d+점으로 제한했습니다\.$/, '')
    .replace(/\s*행사·홍보·교류 기회만 확인되어 사업 매력도를 \d+점으로 제한했습니다\.$/, ' 지원은 행사·홍보·교류 기회에 한정됩니다.')
    .replace('신청 마감일을 명확히 확인하지 못해 기한 미확인 상태입니다.', '신청 마감일이 명확하지 않아 남은 기간을 계산할 수 없습니다.')
}

function OpportunityReason({ reason }: { reason: string }) {
  const parts = opportunityExplanation(reason).split(/(‘[^’\n]{1,50}’|\d{4}년\s*\d{1,2}월\s*\d{1,2}일(?:\s*\d{1,2}시(?:\s*\d{1,2}분)?)?|\d+일(?!자|정))/)
  return (
    <p>{parts.map((part, index) => {
      if (index % 2 === 0 || index > 5) return part
      return <strong key={index} className={/^\d+일$/.test(part) ? 'opportunity-days' : undefined}>{part}</strong>
    })}</p>
  )
}

export function OpportunityScore({ opportunity }: { opportunity: NonNullable<DocumentAnalysis['opportunity']> }) {
  const [showScoreGuide, setShowScoreGuide] = useState(false)
  const guideId = useId()
  const priority = opportunityPriority[opportunity.priority]
  const weights = opportunityMetrics.map(({ weight }, index) => opportunity.weights?.[index] ?? weight)

  return (
    <>
      <AnalysisHeading icon={ChartNoAxesCombined} title="우리 회사의 기회 분석">
        <div className="opportunity-card__tools">
          <button
            type="button"
            className="score-guide-toggle"
            onClick={() => setShowScoreGuide((current) => !current)}
            aria-expanded={showScoreGuide}
            aria-controls={guideId}
          >
            점수 산정 기준
            <ChevronDown size={12} aria-hidden="true" />
          </button>
          <div className="opportunity-total">
            <span><strong>{opportunity.totalScore}</strong> / 100</span>
            <Badge tone={priority[1]}>{priority[0]}</Badge>
          </div>
        </div>
      </AnalysisHeading>

      <div className="score-guide" id={guideId} hidden={!showScoreGuide}>
        <h4>항목별 반영 비율</h4>
        <p>분석 당시 우리 회사의 평가 설정에 따라 네 항목의 점수를 아래 비율로 합산합니다.</p>
        <div className="score-guide__bar" aria-hidden="true">
          {opportunityMetrics.map(({ type }, index) => (
            <span key={type} style={{ flex: weights[index] }} />
          ))}
        </div>
        <dl>
          {opportunityMetrics.map(({ type, label }, index) => (
            <div key={type}><dt>{label}</dt><dd>{weights[index]}%</dd></div>
          ))}
        </dl>
        <div className="score-guide__limit">
          <Info size={16} aria-hidden="true" />
          <p>회사 적합도가 <strong>40점 이하</strong>이면 종합 점수는 <strong>최대 49점</strong>입니다.</p>
        </div>
      </div>

      <div className="opportunity-bars">
        {opportunityMetrics.map(({ type, label, icon: Icon }) => {
          const dimension = opportunity.dimensions.find((item) => item.type === type)
          if (!dimension) return null
          return (
            <div className="opportunity-row" key={type}>
              <div className="opportunity-row__metric">
                <div className="opportunity-row__label">
                  <strong><Icon size={18} aria-hidden="true" />{label}</strong>
                  <span>{dimension.score}</span>
                </div>
                <div className="opportunity-track" aria-hidden="true"><i style={{ width: `${dimension.score}%` }} /></div>
              </div>
              <OpportunityReason reason={dimension.reason} />
            </div>
          )
        })}
      </div>
    </>
  )
}
