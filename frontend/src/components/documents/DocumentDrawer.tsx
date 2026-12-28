import { useEffect, useState } from 'react'
import { ArrowLeft, Bookmark, ExternalLink, RefreshCw } from 'lucide-react'
import { api, ApiError } from '../../api/client'
import type { DocumentDetail, SimilarNoticeResult } from '../../api/types'
import { InlineError, Loading } from '../ui'
import { awaitingAnalysisAction } from '../../utils/documentPresentation'
import { DocumentContent } from './DocumentContent'

const manualProposals = new Map<number, Promise<boolean>>()

export function DocumentDrawer({ detectionId, onClose, bookmarked, bookmarkPending, bookmarkError, onToggleBookmark }: {
  detectionId: number
  onClose: () => void
  bookmarked: boolean
  bookmarkPending: boolean
  bookmarkError: string
  onToggleBookmark: () => void
}) {
  const [detail, setDetail] = useState<DocumentDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [manual, setManual] = useState(() => manualProposals.get(detectionId))
  const [manualError, setManualError] = useState('')

  function prepareProposal() {
    const job = manualProposals.get(detectionId) ?? api.prepareProposal(detectionId)
      .finally(() => manualProposals.delete(detectionId))
    manualProposals.set(detectionId, job)
    setManualError('')
    setManual(job)
  }

  useEffect(() => {
    if (!manual) return
    let active = true
    manual.then(() => {
      if (active) setReload(current => current + 1)
    }, error => {
      if (active) setManualError(error instanceof ApiError ? error.message : '사업 제안을 생성하지 못했습니다. 다시 시도해 주세요.')
    }).finally(() => {
      if (active) setManual(undefined)
    })
    return () => { active = false }
  }, [manual])
  const [similarNotices, setSimilarNotices] = useState<SimilarNoticeResult | null>(null)
  const [similarLoading, setSimilarLoading] = useState(true)
  const hasAnalysis = Boolean(detail?.analysis)

  useEffect(() => {
    let active = true
    let refreshAllowed = true
    let timer: number | undefined
    let controller: AbortController | null = null

    async function loadDetail() {
      if (!active || document.hidden || controller || !refreshAllowed) return
      const requestController = new AbortController()
      controller = requestController
      let timedOut = false
      const deadline = window.setTimeout(() => {
        timedOut = true
        requestController.abort()
      }, 10000)
      try {
        const value = await api.getDocument(detectionId, requestController.signal)
        if (!active) return
        setDetail(value)
        setError('')
        refreshAllowed = value.participationGuide?.rewriteStatus === 'PENDING'
          || value.submissionGuide?.notesStatus === 'PENDING'
          || awaitingAnalysisAction(value.analysisAction)
          || (value.analysisPending && (!value.analysis || value.analysis.proposal.draftStatus === 'GENERATING'))
      } catch (cause) {
        if (!active) return
        setError(timedOut
          ? '상태 확인이 지연되고 있습니다. 잠시 후 다시 확인합니다.'
          : cause instanceof Error ? cause.message : '상세 내용을 불러오지 못했습니다.')
        if (cause instanceof ApiError && cause.status >= 400 && cause.status < 500) {
          refreshAllowed = false
        }
      } finally {
        window.clearTimeout(deadline)
        controller = null
        if (active) {
          setLoading(false)
          if (refreshAllowed && !document.hidden) timer = window.setTimeout(loadDetail, 3000)
        }
      }
    }

    function handleVisibility() {
      window.clearTimeout(timer)
      if (!document.hidden) void loadDetail()
    }

    setError('')
    void loadDetail()
    document.addEventListener('visibilitychange', handleVisibility)
    return () => {
      active = false
      window.clearTimeout(timer)
      controller?.abort()
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }, [detectionId, reload])

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    setSimilarNotices(null)
    if (!hasAnalysis) {
      setSimilarLoading(false)
      return
    }
    setSimilarLoading(true)
    api.getSimilarNotices(detectionId, controller.signal)
      .then((value) => { if (active) setSimilarNotices(value) })
      .catch(() => { if (active) setSimilarNotices(null) })
      .finally(() => { if (active) setSimilarLoading(false) })
    return () => {
      active = false
      controller.abort()
    }
  }, [detectionId, hasAnalysis])

  return (
    <div className="drawer-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <aside className="drawer drawer--detail">
        <div className="drawer__top">
          <button className="button button--subtle" onClick={onClose}><ArrowLeft size={17} />목록으로</button>
          <div className="drawer__actions">
            <button className={`button detail-bookmark${bookmarked ? ' active' : ''}`} disabled={bookmarkPending}
              aria-pressed={bookmarked} aria-label={bookmarked ? '게시글 저장 해제' : '게시글 저장'}
              onClick={onToggleBookmark}>
              <Bookmark size={17} fill={bookmarked ? 'currentColor' : 'none'} />
              {bookmarkPending ? '확인 중' : bookmarked ? '저장됨' : '저장'}
            </button>
            {detail && <a className="button button--secondary" href={detail.originalUrl} target="_blank" rel="noreferrer">원문 보기<ExternalLink size={16} /></a>}
          </div>
        </div>
        {bookmarkError && <InlineError message={bookmarkError} />}
        {error && <>
          <InlineError message={error} />
          <button className="button button--subtle" onClick={() => {
            if (!detail) setLoading(true)
            setReload((current) => current + 1)
          }}><RefreshCw size={16} />다시 불러오기</button>
        </>}
        {loading ? <Loading label="문서 내용을 정리하고 있어요" /> : detail && (
          <DocumentContent
            detail={detail}
            pending={Boolean(manual)}
            manualError={manualError}
            onGenerate={prepareProposal}
            similarNotices={similarNotices}
            similarLoading={similarLoading}
          />
        )}
      </aside>
    </div>
  )
}
