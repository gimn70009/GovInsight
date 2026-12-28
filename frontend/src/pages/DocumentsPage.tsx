import { useSearchParams } from 'react-router-dom'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ChartNoAxesColumnIncreasing,
  Clock3,
  Bookmark,
  CalendarDays,
  ChevronDown,
  FileSearch2,
  RefreshCw,
  RotateCcw,
  Search,
} from 'lucide-react'
import { api } from '../api/client'
import type { DocumentDetection, DocumentPageResponse, MonitoringRun, OpportunityPriority } from '../api/types'
import { EmptyState, InlineError, Loading, Pagination } from '../components/ui'
import { opportunityPriority, awaitingAnalysisAction } from '../utils/documentPresentation'
import { type RunFilter, RunPicker, DocumentPicker } from '../components/documents/DocumentPickers'
import { DocumentDrawer } from '../components/documents/DocumentDrawer'
import { DocumentList } from '../components/documents/DocumentList'

type DocumentSort = 'LATEST' | 'OPPORTUNITY_SCORE'

export default function DocumentsPage() {
  const [searchParams] = useSearchParams()
  const linkedRunId = Number(searchParams.get('runId'))
  const [savedOnly, setSavedOnly] = useState(false)
  const [bookmarkIds, setBookmarkIds] = useState<number[]>([])
  const [bookmarkReady, setBookmarkReady] = useState(false)
  const [savingIds, setSavingIds] = useState<number[]>([])
  const savingRef = useRef(new Set<number>())
  const loadSequence = useRef(0)
  const loadAbort = useRef<AbortController | null>(null)
  const [documents, setDocuments] = useState<DocumentDetection[]>([])
  const [runs, setRuns] = useState<MonitoringRun[]>([])
  const [selectedRunId, setSelectedRunId] = useState<RunFilter | null>(() => Number.isSafeInteger(linkedRunId) && linkedRunId > 0 ? linkedRunId : null)
  const [page, setPage] = useState(0)
  const [pages, setPages] = useState(0)
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [appliedQuery, setAppliedQuery] = useState('')
  const [priorityFilter, setPriorityFilter] = useState<'ALL' | OpportunityPriority>('ALL')
  const [priorityCounts, setPriorityCounts] = useState<DocumentPageResponse['priorityCounts']>()
  const [sort, setSort] = useState<DocumentSort>('LATEST')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [appliedFrom, setAppliedFrom] = useState('')
  const [appliedTo, setAppliedTo] = useState('')
  const [showDateFilter, setShowDateFilter] = useState(false)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [selectedVersionId, setSelectedVersionId] = useState<number | null>(null)
  const [bookmarkError, setBookmarkError] = useState('')

  const loadRuns = useCallback(async () => {
    try {
      const data = await api.getRuns(0, 50)
      setRuns(data.content)
      setSelectedRunId((current) => current ?? data.content[0]?.runId ?? 'ALL')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '모니터링 실행 이력을 불러오지 못했습니다.')
      setSelectedRunId((current) => current ?? 'ALL')
    }
  }, [])

  const load = useCallback(async (background = false) => {
    if (selectedRunId === null) return
    const sequence = ++loadSequence.current
    loadAbort.current?.abort()
    const controller = new AbortController()
    loadAbort.current = controller
    if (!background) setLoading(true)
    setError('')
    try {
      const data = await api.getDocuments(
        page,
        20,
        appliedFrom || undefined,
        appliedTo || undefined,
        savedOnly || selectedRunId === 'ALL' ? undefined : selectedRunId,
        sort,
        savedOnly,
        appliedQuery,
        priorityFilter === 'ALL' ? undefined : priorityFilter,
        controller.signal,
      )
      if (sequence !== loadSequence.current) return
      setDocuments(data.content)
      setPages(data.totalPages)
      setTotal(data.totalElements)
      setPriorityCounts(data.priorityCounts)
    } catch (cause) {
      if (sequence === loadSequence.current) setError(cause instanceof Error ? cause.message : '감지 문서를 불러오지 못했습니다.')
    } finally {
      if (sequence === loadSequence.current) setLoading(false)
    }
  }, [page, appliedFrom, appliedTo, selectedRunId, sort, savedOnly, appliedQuery, priorityFilter])

  const currentLoad = useRef(load)
  useEffect(() => { currentLoad.current = load }, [load])

  useEffect(() => {
    void loadRuns()
  }, [loadRuns])

  const cancelLoad = useCallback(() => {
    loadSequence.current++
    loadAbort.current?.abort()
  }, [])

  useEffect(() => {
    void load()
    return cancelLoad
  }, [load, cancelLoad])

  useEffect(() => {
    if (loading || selectedId || !documents.some(item => item.analysisStatus === 'PENDING' || awaitingAnalysisAction(item.analysisAction))) return
    let active = true
    let timer: number
    async function refresh() {
      if (!active) return
      if (!document.hidden) await load(true)
      if (active) timer = window.setTimeout(refresh, 5000)
    }
    timer = window.setTimeout(refresh, 5000)
    return () => { active = false; window.clearTimeout(timer) }
  }, [documents, loading, selectedId, load])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setPage(0)
      setAppliedQuery(query.trim())
    }, 250)
    return () => window.clearTimeout(timer)
  }, [query])

  useEffect(() => {
    let active = true
    api.getBookmarkIds().then((ids) => {
      if (active) { setBookmarkIds(ids); setBookmarkReady(true) }
    }).catch((cause) => {
      if (active) setError(cause instanceof Error ? cause.message : '저장한 게시글을 불러오지 못했습니다.')
    })
    return () => { active = false }
  }, [])

  const toggleBookmark = async (versionId: number) => {
    if (!bookmarkReady || savingRef.current.has(versionId)) return
    setBookmarkError('')
    const saved = !bookmarkIds.includes(versionId)
    savingRef.current.add(versionId)
    setSavingIds([...savingRef.current])
    try {
      await api.setBookmark(versionId, saved)
      setBookmarkIds((ids) => saved ? [...new Set([...ids, versionId])] : ids.filter((id) => id !== versionId))
      if (savedOnly && !saved) {
        if (documents.length === 1 && page > 0) setPage(page - 1)
        else await currentLoad.current()
      }
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : '게시글 저장 상태를 변경하지 못했습니다.'
      setError(message)
      setBookmarkError(message)
    } finally {
      savingRef.current.delete(versionId)
      setSavingIds([...savingRef.current])
    }
  }

  const applyDateRange = () => {
    if (from && to && from > to) {
      setError('시작 일시는 종료 일시보다 늦을 수 없습니다.')
      return
    }
    setError('')
    setPage(0)
    setAppliedFrom(from)
    setAppliedTo(to)
    setShowDateFilter(false)
  }

  const resetDateRange = () => {
    setFrom('')
    setTo('')
    setPage(0)
    setAppliedFrom('')
    setAppliedTo('')
    setShowDateFilter(false)
  }

  const dateFilterLabel = appliedFrom || appliedTo
    ? `${appliedFrom ? appliedFrom.slice(5).replace('T', ' ') : '처음'} – ${appliedTo ? appliedTo.slice(5).replace('T', ' ') : '현재'}`
    : '기간 설정'

  return (
    <div className="page">
      <header className="page-header documents-heading">
        <div>
          <span className="eyebrow">DOCUMENTS</span>
          <div className="documents-heading__title">
            <h1>감지된 게시글</h1>
            <div className="header-stat" aria-live="polite">
              <strong>{total.toLocaleString()}건</strong>
            </div>
          </div>
          <p>{savedOnly ? '저장한 모든 버전을 보여드려요. 변경 없이 다시 수집된 글은 한 번만 표시됩니다.'
            : '새로 올라오거나 달라진 공고를 확인하고, 우리 회사에 필요한 내용을 살펴보세요.'}</p>
        </div>
        {!savedOnly && (
          <RunPicker
            runs={runs}
            value={selectedRunId}
            onChange={id => { setPage(0); setSelectedRunId(id) }}
          />
        )}
      </header>

      {error && <InlineError message={error} />}

      <section className="panel documents-panel">
        <div className="document-filter-header">
          <div className="document-filter-header__filters">
            <div className="filter-tabs" role="group" aria-label="대응 우선순위">
              {([['ALL', 'all'], ['HIGH', 'high'], ['NORMAL', 'normal'], ['LOW', 'low']] as const).map(([value, key]) => {
                const [label, tone] = value === 'ALL' ? ['전체', 'info'] : opportunityPriority[value]
                const count = priorityCounts?.[key]
                return (
                  <button
                    key={value}
                    type="button"
                    className={`badge badge--${tone}`}
                    aria-label={label}
                    aria-description={count != null ? `${count.toLocaleString()}건` : undefined}
                    aria-pressed={priorityFilter === value}
                    onClick={() => { setPage(0); setPriorityFilter(value) }}
                  >
                    {label}
                    {count != null && <span className="filter-tabs__count">{count.toLocaleString()}</span>}
                  </button>
                )
              })}
            </div>
            <button className={`saved-filter${savedOnly ? ' active' : ''}`} aria-pressed={savedOnly}
              onClick={() => { setSavedOnly(!savedOnly); setPage(0); setQuery(''); setAppliedQuery(''); setPriorityFilter('ALL'); resetDateRange() }}>
              <Bookmark size={15} fill={savedOnly ? 'currentColor' : 'none'} />저장한 게시글
              {bookmarkReady && <span>{bookmarkIds.length}</span>}
            </button>
          </div>
          <div className="document-filter-header__tools">
            <label className="search-box">
              <Search size={17} />
              <input aria-label="기관, 게시판, 제목 검색" maxLength={500} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="기관, 게시판, 제목 검색" />
            </label>
            <div className="date-filter-menu">
              <button
                className={`date-filter-trigger${appliedFrom || appliedTo ? ' active' : ''}`}
                onClick={() => setShowDateFilter((visible) => !visible)}
                aria-expanded={showDateFilter}
              >
                <CalendarDays size={15} />
                <span>{dateFilterLabel}</span>
                <ChevronDown size={14} />
              </button>
              {showDateFilter && (
                <div className="date-filter-popover">
                  <div className="date-filter-popover__header">
                    <strong>확인 기간 설정</strong>
                    <small>선택한 실행 안에서 확인 일시로 조회해요.</small>
                  </div>
                  <label>
                    <span>시작 일시</span>
                    <input type="datetime-local" value={from} onChange={(event) => setFrom(event.target.value)} />
                  </label>
                  <label>
                    <span>종료 일시</span>
                    <input type="datetime-local" value={to} onChange={(event) => setTo(event.target.value)} />
                  </label>
                  <div className="date-filter-popover__actions">
                    <button className="button button--subtle" onClick={resetDateRange}>
                      <RotateCcw size={14} /> 초기화
                    </button>
                    <button className="button button--primary" onClick={applyDateRange}>적용</button>
                  </div>
                </div>
              )}
            </div>
            <DocumentPicker<DocumentSort>
              name="sort"
              label="정렬 기준"
              value={sort}
              choices={[
                { id: 'LATEST', title: '최신순', icon: Clock3 },
                { id: 'OPPORTUNITY_SCORE', title: '기회 점수 높은 순', icon: ChartNoAxesColumnIncreasing },
              ]}
              onChange={next => { setPage(0); setSort(next) }}
            />
            <button className="icon-button" onClick={() => void load()} aria-label="새로고침" title="새로고침">
              <RefreshCw size={17} />
            </button>
          </div>
        </div>

        {loading ? (
          <Loading />
        ) : documents.length === 0 ? (
          <EmptyState
            icon={<FileSearch2 />}
            title={savedOnly && bookmarkIds.length === 0 ? "아직 저장한 게시글이 없어요" : "조건에 맞는 게시글이 없어요"}
            description={savedOnly && bookmarkIds.length === 0 ? "목록 오른쪽 북마크를 눌러 다시 보고 싶은 게시글을 저장하세요." : "검색어, 대응 우선순위 또는 확인 일시를 바꿔 다시 확인해 보세요."}
          />
        ) : (
          <DocumentList
            documents={documents}
            bookmarkIds={bookmarkIds}
            bookmarkReady={bookmarkReady}
            savingIds={savingIds}
            onSelect={(item) => {
              setSelectedId(item.detectionId)
              setSelectedVersionId(item.versionId)
              setBookmarkError('')
            }}
            onToggleBookmark={(versionId) => void toggleBookmark(versionId)}
          />
        )}
        <Pagination page={page} totalPages={pages} onChange={setPage} />
      </section>

      {selectedId && selectedVersionId && <DocumentDrawer key={selectedId} detectionId={selectedId} onClose={() => { setSelectedId(null); void load() }}
        bookmarked={bookmarkIds.includes(selectedVersionId)} bookmarkPending={!bookmarkReady || savingIds.includes(selectedVersionId)}
        bookmarkError={bookmarkError} onToggleBookmark={() => void toggleBookmark(selectedVersionId)} />}
    </div>
  )
}
