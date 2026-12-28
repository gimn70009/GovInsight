import { useEffect, useRef, useState } from 'react'
import { ChevronDown, RefreshCw, Sparkles, ShieldCheck } from 'lucide-react'
import { api } from '../../api/client'
import type { SimilarNoticeResult } from '../../api/types'
import { normalizeLegalNarrative } from '../../utils/noticePresentation'
import { formatLegalFinding, splitLegalComparison } from '../../utils/documentPresentation'
import { type ExpandedCell, ExpandableComparisonCell } from './ComparisonCell'

interface LegalReviewProps {
  currentId: number
  similarId: number
  review: SimilarNoticeResult['similarNotices'][number]['legalReview']
  onExpand: (cell: ExpandedCell) => void
}

const labels: Record<string, string> = {
  DUPLICATE_SUPPORT: '중복지원', COST_DOUBLE_COUNTING: '사업비·인건비 중복계상',
  RESULT_IP_REUSE: '성과물·지식재산 재사용', CONFIDENTIALITY: '비밀정보·영업비밀',
  PROPOSAL_TEXT_REUSE: '제안서 문장·자료 재사용',
}

const missingReview = {
  checks: Object.entries(labels).map(([type, label]) => ({
    type,
    label,
    finding: '원문 기반 분석 결과를 아직 확인하지 못했습니다.',
    evidence: '',
  })),
  disclaimer: '공고 원문 기반의 사전 위험 점검이며 법률 자문이 아닙니다. 최종 신청 전 공고 담당기관과 법무·재무 담당자의 확인이 필요합니다.',
}

export function LegalReview({ currentId, similarId, review, onExpand }: LegalReviewProps) {
  const { checks, disclaimer } = review ?? missingReview
  return (
    <section className="legal-review">
      <LegalPairInsightPanel key={`${currentId}-${similarId}`} currentId={currentId} similarId={similarId} review={review} />
      <div className="legal-review__check-list">
        {checks.map((check) => {
          const findings = splitLegalComparison(formatLegalFinding(check.finding))
          const evidence = splitLegalComparison(check.evidence)
          return (
            <details key={check.type}>
              <summary>
                <strong>{check.label}</strong>
                <span aria-hidden="true"><ChevronDown size={15} /></span>
              </summary>
              <div className="legal-review__detail">
                <div className="legal-review__sources">
                  {(['current', 'similar'] as const).map((side) => {
                    const label = side === 'current' ? '현재 공고' : '유사 공고'
                    const content = evidence[side]
                    return (
                      <section key={side}>
                        <small>{label}</small>
                        <p>{normalizeLegalNarrative(findings[side])}</p>
                        {content && (
                          <blockquote>
                            <b>관련 원문</b>
                            <ExpandableComparisonCell content={content}
                              onExpand={() => onExpand({ title: label + ' 원문 근거', content })} />
                          </blockquote>
                        )}
                      </section>
                    )
                  })}
                </div>
              </div>
            </details>
          )
        })}
      </div>
      <p className="legal-review__disclaimer">{disclaimer}</p>
    </section>
  )
}

function LegalPairInsightPanel({ currentId, similarId, review }: Omit<LegalReviewProps, 'onExpand'>) {
  const [result, setResult] = useState<Awaited<ReturnType<typeof api.compareLegalPair>> | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const active = useRef<AbortController | null>(null)
  useEffect(() => {
    setResult(null)
    setLoading(false)
    setError('')
    return () => active.current?.abort()
  }, [review])
  const unavailableMessage = '요약을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요. 아래 공고별 내용은 바로 확인할 수 있습니다.'
  const statusMessage = loading
    ? '공고에 적힌 조건을 비교하고 있습니다. 잠시만 기다려 주세요.'
    : error || (result?.status === 'NEEDS_EVIDENCE'
      ? '비교에 필요한 조항이 부족해 요약을 만들지 못했습니다. 아래 항목을 펼쳐 공고별 내용과 관련 원문을 확인해 주세요.'
      : result?.status === 'UNAVAILABLE' ? unavailableMessage : '')
  const canCompare = !result || result.status === 'UNAVAILABLE'
  const retrying = Boolean(error) || result?.status === 'UNAVAILABLE'

  async function compare() {
    active.current?.abort()
    const controller = new AbortController()
    active.current = controller
    setLoading(true)
    setError('')
    try {
      const response = await api.compareLegalPair(currentId, similarId, controller.signal)
      if (!controller.signal.aborted) setResult(response)
    } catch {
      if (!controller.signal.aborted) setError(unavailableMessage)
    } finally {
      if (!controller.signal.aborted) setLoading(false)
    }
  }
  return <div className="legal-pair-insight">
    <div className="legal-pair-insight__header">
      <div className="legal-pair-insight__heading">
        <span className="legal-pair-insight__icon" aria-hidden="true"><ShieldCheck size={19} /></span>
        <div>
          <h4>함께 신청할 때 주의할 점</h4>
          <p className="legal-pair-insight__description">두 공고의 중복지원 제한, 비용 중복 청구, 제안서 재사용 조건을 비교합니다.</p>
        </div>
      </div>
      {canCompare && <button type="button" className="legal-pair-insight__button" disabled={loading} onClick={compare}>
        {loading ? <RefreshCw size={14} className="legal-pair-insight__spinner" aria-hidden="true" /> : <Sparkles size={14} aria-hidden="true" />}
        {loading ? '요약 중…' : retrying ? '다시 시도' : '주의사항 요약'}
      </button>}
    </div>
    <div role="status" aria-live="polite" aria-atomic="true">
      {statusMessage && <p className="legal-pair-insight__status">{statusMessage}</p>}
      {result?.status === 'COMPLETED' && <p className="legal-pair-insight__status">확인된 조항을 바탕으로 정리한 주의사항입니다. 자세한 원문은 아래 항목에서 확인할 수 있습니다.</p>}
    </div>
    {result?.status === 'COMPLETED' && <div className="legal-pair-insight__results">
      {result.insights.map((item) => <article key={item.type}>
        <h5>{labels[item.type] ?? '신청 조건'}</h5>
        <dl>
          <dt>공고별 조건</dt><dd>{normalizeLegalNarrative(item.comparison)}</dd>
          <dt>주의할 점</dt><dd>{normalizeLegalNarrative(item.implication)}</dd>
          <dt>직접 확인할 내용</dt><dd>{normalizeLegalNarrative(item.verification)}</dd>
        </dl>
      </article>)}
    </div>}
  </div>
}
