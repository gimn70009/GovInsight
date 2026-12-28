import type { BusinessTypeCode, DocumentDetail } from '../api/types'
import { BusinessTypeIllustration } from './BusinessTypeIllustration'

const labels: Record<BusinessTypeCode, string> = {
  RND: '연구개발(R&D)', DEMONSTRATION: '실증·시범', COMMERCIALIZATION: '제품화·사업화',
  ADOPTION: '설비·시스템 도입', CERTIFICATION: '시험·인증', SPACE: '공간·입주',
  MARKET: '판로·마케팅',
  EXPORT: '수출·해외진출',
  FINANCE: '자금·금융',
  INVESTMENT: '투자·투자유치',
  WORKFORCE: '채용·고용지원',
  EDUCATION: '교육·인재양성',
  ADVISORY: '컨설팅·전문지원',
  SURVEY: '조사·정책연구',
  IP: '지식재산·특허',
  STARTUP: '창업·보육',
  TRANSFER: '기술이전·거래',
  SAFETY: '안전·작업환경 개선',
  COST_RELIEF: '경영안정·비용지원',
  QUALIFICATION: '자격·기량검증',
  WORK_EXPERIENCE: '일경험·취업연계',
  DATA: '데이터·정보지원',
  INTERNATIONAL: '국제협력·교류',
  NETWORKING: '행사·네트워킹',
  COMPREHENSIVE: '종합지원',
}

export function BusinessTypeRow({ detail }: { detail: DocumentDetail }) {
  const type = detail.businessType
  const notApplicable = type?.status === 'NOT_APPLICABLE'
  const notice = notApplicable ? type.noticeNature : null
  const activity = type?.status === 'CLASSIFIED' ? type.code : null
  const label = activity ? labels[activity] : notice?.label
  const illustration = activity ?? notice?.code ?? 'GENERAL'
  const pending = !label && !notApplicable && detail.analysisStatus !== 'FAILED' && detail.analysisPending

  return <tr className="business-summary__type-row">
    <th scope="row">사업 유형</th>
    <td className={label ? 'business-summary__type-cell' : undefined}>
      {label ? (
        <div className="business-summary__type-content">
          <strong className="business-summary__type-label">{label}</strong>
          <BusinessTypeIllustration code={illustration} />
        </div>
      ) : (
        <strong className="business-summary__type-status">
          {notApplicable ? '해당 없음' : pending ? '분석 중' : detail.analysisStatus === 'FAILED' ? '분석 실패' : '확인 필요'}
        </strong>
      )}
    </td>
  </tr>
}
