import { useEffect, useState } from 'react'
import { CalendarDays, Download, File, FileWarning, Paperclip, Sparkles } from 'lucide-react'
import { ProposalWriter } from '../ProposalWriter'
import { BusinessSummary } from '../BusinessSummary'
import { ProposalBrief, ProposalPreview, ProposalSpinner } from '../ProposalBrief'
import type { DocumentDetail, SimilarNoticeResult } from '../../api/types'
import { Badge, EmptyState } from '../ui'
import { isApplicationExpired } from '../../utils/noticePresentation'
import { missingAnalysisNotice } from '../../utils/analysisStatus'
import {
  awaitingAnalysisAction,
  formatDate,
  formatDateTime,
  formatBytes,
  isProposalSummary,
  formatProposalDraftBody,
} from '../../utils/documentPresentation'
import { AnalysisActionBadge, ChangeBadge, AnalysisHeading } from './DocumentAnalysisUI'
import { DocumentAnalysisTab } from './DocumentAnalysisTab'
import { SimilarNoticeComparison } from './SimilarNoticeComparison'

interface DocumentContentProps {
  detail: DocumentDetail
  pending: boolean
  manualError: string
  onGenerate: () => void
  similarNotices: SimilarNoticeResult | null
  similarLoading: boolean
}

type DetailTab = 'SUMMARY' | 'ANALYSIS' | 'PROPOSAL' | 'SIMILAR'

export function DocumentContent({
  detail, pending, manualError, onGenerate, similarNotices, similarLoading,
}: DocumentContentProps) {
  const [activeDetailTab, setActiveDetailTab] = useState<DetailTab>('SUMMARY')
  const analysis = detail.analysis
  const analysisNotice = missingAnalysisNotice(detail)
  const applicationExpired = isApplicationExpired(detail.analysis)
  const proposalDraft = analysis?.proposal
  const showProposalTab = Boolean(proposalDraft) || analysisNotice.pending
  const tabs: { id: DetailTab; label: string }[] = [
    { id: 'SUMMARY', label: '사업 요약' },
    { id: 'ANALYSIS', label: '공고 분석' },
  ]
  if (showProposalTab) tabs.push({ id: 'PROPOSAL', label: '사업 제안' })
  if (analysis) {
    const count = !similarLoading && similarNotices ? ` ${similarNotices.similarNotices.length}` : ''
    tabs.push({ id: 'SIMILAR', label: `유사 공고 비교${count}` })
  }

  useEffect(() => {
    setActiveDetailTab('SUMMARY')
  }, [detail.detectionId])

  function renderTab() {
    if (activeDetailTab === 'SUMMARY') return <BusinessSummary detail={detail} />
    if (!analysis) {
      if (activeDetailTab === 'PROPOSAL' && analysisNotice.pending) return <ProposalSpinner />
      return (
        <div className={analysisNotice.pending ? undefined : 'analysis-failure'}>
          <EmptyState icon={analysisNotice.pending ? <Sparkles /> : <FileWarning />}
            title={analysisNotice.title}
            description={analysisNotice.description} />
        </div>
      )
    }
    if (activeDetailTab === 'ANALYSIS') {
      return <DocumentAnalysisTab detail={detail} analysis={analysis} applicationExpired={applicationExpired} />
    }
    if (activeDetailTab === 'SIMILAR') {
      return (
        <SimilarNoticeComparison
          currentId={detail.detectionId}
          currentTitle={detail.title}
          currentOriginalUrl={detail.originalUrl}
          result={similarNotices}
          loading={similarLoading}
        />
      )
    }

    // 준비 자료와 작성기는 탭을 바꿔도 편집 상태가 유지되도록 아래에서 계속 렌더링한다.
    if (!proposalDraft || proposalDraft.preparation) return null
    if (proposalDraft.draftSections.length === 0) {
      return (
        <ProposalPreview
          analysis={analysis}
          pending={pending || (proposalDraft.draftStatus === 'GENERATING' && detail.analysisPending)}
          refreshing={awaitingAnalysisAction(detail.analysisAction)}
          error={manualError}
          onGenerate={onGenerate}
        />
      )
    }
    const proposalSummary = proposalDraft.draftSections.find((section) => isProposalSummary(section.title))
    const proposalWritingSections = proposalDraft.draftSections.filter((section) => !isProposalSummary(section.title))
    return (
      <section className="detail-section proposal-draft-panel">
        {proposalSummary && (
          <article className="proposal-executive-summary">
            <small>PROPOSAL SUMMARY</small>
            <h4>제안 요약</h4>
            <p>{formatProposalDraftBody(proposalSummary.body)}</p>
          </article>
        )}
        {proposalWritingSections.length > 0 && (
          <div className="proposal-draft-sections">
            {proposalWritingSections.map((section, index) => (
              <article key={`${section.title}-${index}`}><span>{index + 1}</span><div><h4>{section.title}</h4><p>{formatProposalDraftBody(section.body)}</p></div></article>
            ))}
          </div>
        )}
      </section>
    )
  }

  return (
    <div className="document-detail">
      <header className="document-detail__header">
        <div className="document-kicker"><span>{detail.organizationName}</span><i />{detail.boardName}</div>
        <h2>{detail.title}</h2>
        <div className="document-meta">
          <span><CalendarDays size={15} />{formatDate(detail.publishedAt)}</span>
          <ChangeBadge type={detail.changeType} />
          <AnalysisActionBadge action={detail.analysisAction} />
          <span>마지막 확인 {formatDateTime(detail.lastCheckedAt)}</span>
        </div>
        {detail.analysisAction === 'REANALYZING' && <p role="status">재분석이 끝날 때까지 이전 분석 결과를 표시합니다.</p>}
        {detail.analysisAction === 'REANALYSIS_FAILED' && <p role="status">재분석에 실패해 이전 분석 결과를 표시합니다.</p>}
      </header>

      <nav className="detail-tabs detail-tabs--summary" aria-label="문서 상세 보기">
        {tabs.map(({ id, label }) => (
          <button
            key={id}
            aria-pressed={activeDetailTab === id}
            className={activeDetailTab === id ? 'active' : ''}
            onClick={() => setActiveDetailTab(id)}
          >
            {label}
          </button>
        ))}
      </nav>

      {renderTab()}

      {proposalDraft?.preparation && (
        <ProposalBrief preparation={proposalDraft.preparation} keyPoints={analysis?.keyPoints}
          advisory={proposalDraft.draftStatus === 'STRATEGY_READY'} businessType={detail.businessType}
          active={activeDetailTab === 'PROPOSAL'} deadline={analysis?.applicationDeadline} expired={applicationExpired} />
      )}
      {showProposalTab && <ProposalWriter key={detail.detectionId} detectionId={detail.detectionId}
        active={activeDetailTab === 'PROPOSAL'} expired={applicationExpired} />}

      {activeDetailTab === 'ANALYSIS' && <section className="analysis-panel attachments">
        <AnalysisHeading icon={Paperclip} title="첨부파일">
          {detail.attachments.length > 0 && <Badge>{detail.attachments.length}개</Badge>}
        </AnalysisHeading>
        {detail.attachments.length === 0 ? (
          <p className="attachments-empty">등록된 첨부파일이 없어요.</p>
        ) : (
          detail.attachments.map((file) => (
            <a key={file.downloadUrl} href={file.downloadUrl} target="_blank" rel="noreferrer" className="attachment-row">
              <span className="file-icon"><File size={18} /></span>
              <span>
                <strong>{file.fileName}</strong>
                <small>
                  {file.fileExtension.toUpperCase()} · {formatBytes(file.fileSize)}
                  {file.parseStatus !== 'FAILED' && ` · ${file.parseStatus === 'COMPLETED' ? '내용 분석 완료' : '내용 분석 미지원'}`}
                  {file.parseStatus === 'FAILED' && (
                    <span
                      className="attachment-failure-badge"
                      title={file.fileSize == null ? '첨부파일을 다운로드하지 못했어요' : '첨부파일 내용을 읽지 못했어요'}
                    >
                      {file.fileSize == null ? '다운로드 실패' : '읽기 실패'}
                    </span>
                  )}
                </small>
              </span>
              <Download size={18} />
            </a>
          ))
        )}
      </section>}
    </div>
  )
}
