import { useEffect, useState } from 'react'
import { ExternalLink, Search } from 'lucide-react'
import type { SimilarNoticeResult } from '../../api/types'
import { InlineError, Loading } from '../ui'
import { type ExpandedCell, ExpandableComparisonCell, ComparisonCellDialog } from './ComparisonCell'
import { LegalReview } from './LegalReview'

interface SimilarNoticeComparisonProps {
  currentId: number
  result: SimilarNoticeResult | null
  loading: boolean
  currentTitle: string
  currentOriginalUrl: string
}

export function SimilarNoticeComparison({
  currentId, result, loading, currentTitle, currentOriginalUrl,
}: SimilarNoticeComparisonProps) {
  const [selectedIndex, setSelectedIndex] = useState(0)
  const [expandedCell, setExpandedCell] = useState<ExpandedCell | null>(null)
  useEffect(() => { setSelectedIndex(0) }, [result])

  if (loading) return <Loading label="기존 공고와 사업 목적과 수행 내용을 비교하고 있어요" />
  if (!result) return <InlineError message="비교 결과를 불러오지 못했습니다. 분석 완료 여부를 확인하고 문서를 다시 열어주세요." />
  if (result.similarNotices.length === 0) {
    return (
      <section className="detail-section similar-notice-empty">
        <span><Search size={22} /></span>
        <h3>현재 비교 기준을 충족하는 공고가 없습니다</h3>
        <p>분석된 공고 중 하이브리드 검색과 최종 선택 기준을 충족하는 결과가 없습니다.</p>
      </section>
    )
  }

  const selected = result.similarNotices[Math.min(selectedIndex, result.similarNotices.length - 1)]
  const rows = [
    { label: '기관', current: result.currentNotice.organizationName, similar: selected.comparison.organizationName },
    { label: '사업 목적', current: result.currentNotice.purpose, similar: selected.comparison.purpose },
    { label: '지원 규모', current: result.currentNotice.supportScale, similar: selected.comparison.supportScale },
    { label: '접수 마감', current: result.currentNotice.applicationDeadline, similar: selected.comparison.applicationDeadline },
    { label: '신청 자격', current: result.currentNotice.eligibility, similar: selected.comparison.eligibility },
    { label: '필수 파트너', current: result.currentNotice.requiredPartner, similar: selected.comparison.requiredPartner },
  ]

  return (
    <section className="detail-section similar-notice-panel">
      <div className="similar-notice-panel__header">
        <div><small>SIMILAR NOTICE</small><h3>유사 공고 비교</h3><p>공통점과 신청 조건을 비교해 보세요.</p></div>
      </div>
      {result.similarNotices.length > 1 && (
        <label className="similar-notice-select">
          <span>비교할 공고</span>
          <select value={selectedIndex} onChange={(event) => setSelectedIndex(Number(event.target.value))}>
            {result.similarNotices.map((notice, index) => (
              <option key={notice.detectionId} value={index}>{notice.title}</option>
            ))}
          </select>
        </label>
      )}
      <div className="similar-comparison-table-wrap">
        <table className="similar-comparison-table">
          <thead>
            <tr>
              <th>비교 항목</th>
              <th><ComparisonNoticeHeader label="현재 공고" title={currentTitle} url={currentOriginalUrl} /></th>
              <th><ComparisonNoticeHeader label="유사 공고" title={selected.title} url={selected.originalUrl} /></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label}>
                <th>{row.label}</th>
                <td>
                  <ExpandableComparisonCell content={row.current}
                    onExpand={() => setExpandedCell({ title: '현재 공고 · ' + row.label, content: row.current })} />
                </td>
                <td>
                  <ExpandableComparisonCell content={row.similar}
                    onExpand={() => setExpandedCell({ title: '유사 공고 · ' + row.label, content: row.similar })} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <LegalReview currentId={currentId} similarId={selected.detectionId}
        review={selected.legalReview} onExpand={setExpandedCell} />
      {expandedCell && <ComparisonCellDialog {...expandedCell} onClose={() => setExpandedCell(null)} />}
    </section>
  )
}

function ComparisonNoticeHeader({ label, title, url }: { label: string; title: string; url: string }) {
  return (
    <div className="comparison-notice-header">
      <small>{label}</small>
      <strong>{title}</strong>
      <a href={url} target="_blank" rel="noreferrer">원문 보기<ExternalLink size={13} /></a>
    </div>
  )
}
