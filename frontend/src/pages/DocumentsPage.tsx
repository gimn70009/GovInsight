import { useSearchParams } from 'react-router-dom'
import { type ReactNode, useCallback, useEffect, useId, useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowDownWideNarrow,
  Building2,
  ChartNoAxesColumnIncreasing,
  ChartNoAxesCombined,
  ClipboardCheck,
  Gem,
  type LucideIcon,
  Landmark,
  Layers,
  Check,
  Clock3,
  Bookmark,
  CalendarDays,
  ChevronDown,
  Download,
  ExternalLink,
  File,
  FileSearch2,
  FileWarning,
  Info,
  Lightbulb,
  List,
  Paperclip,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  ShieldCheck,
  X,
} from 'lucide-react'
import { api, ApiError } from '../api/client'
import { ProposalWriter } from '../components/ProposalWriter'
import { BusinessSummary } from '../components/BusinessSummary'
import { visibleMeetingAgenda } from '../utils/meetingAgenda'
import type { ChangeType, DocumentAnalysis, DocumentDetail, DocumentDetection, DocumentPageResponse, MonitoringRun, OpportunityDimensionType, OpportunityPriority, SimilarNoticeResult } from '../api/types'
import { Badge, EmptyState, InlineError, Loading, Pagination } from '../components/ui'

import { companyWording, insightParts, isApplicationExpired, normalizeLegalNarrative } from '../utils/noticePresentation'
import { companyCapabilities } from '../utils/companyCapabilities'
import { analysisStatusPresentation, missingAnalysisNotice } from '../utils/analysisStatus'

const opportunityMetrics: { type: OpportunityDimensionType; label: string; icon: LucideIcon; weight: number }[] = [
  { type: 'COMPANY_FIT', label: '회사 적합도', icon: Building2, weight: 50 },
  { type: 'BUSINESS_VALUE', label: '사업 매력도', icon: Gem, weight: 20 },
  { type: 'FEASIBILITY', label: '실행 가능성', icon: ClipboardCheck, weight: 20 },
  { type: 'URGENCY', label: '긴급도', icon: Clock3, weight: 10 },
]
const opportunityPriority = {
  HIGH: ['우선 검토', 'danger'],
  NORMAL: ['검토 권장', 'warning'],
  LOW: ['참고', 'neutral'],
} as const

const analysisActions = {
  CHECKING: ['분석 대상 확인 중', 'neutral'],
  ANALYZED: ['분석 완료', 'success'],
  REANALYZING: ['재분석 중', 'info'],
  REANALYZED: ['재분석 완료', 'success'],
  REUSED: ['기존 분석 활용', 'neutral'],
  REANALYSIS_FAILED: ['재분석 실패', 'warning'],
}

function awaitingAnalysisAction(action: DocumentDetection['analysisAction']) {
  return action === 'REANALYZING' || action === 'CHECKING'
}

function AnalysisActionBadge({ action }: { action: DocumentDetection['analysisAction'] }) {
  const presentation = action && analysisActions[action]
  return presentation ? <Badge tone={presentation[1]}>{presentation[0]}</Badge> : null
}

const changeLabel: Record<ChangeType, string> = {
  NEW_DOCUMENT: '신규',
  UPDATED_DOCUMENT: '수정',
  UNCHANGED_DOCUMENT: '변경 없음',
}
const eligibility = {
  ELIGIBLE: ['지원 가능', 'success'],
  INELIGIBLE: ['지원 불가능', 'danger'],
  REVIEW_REQUIRED: ['추가 검토 필요', 'warning'],
} as const
const favorability = {
  FAVORABLE: ['유리한 변경', 'success'],
  UNFAVORABLE: ['불리한 변경', 'danger'],
  NEUTRAL: ['영향 없음', 'neutral'],
  NOT_APPLICABLE: ['비교 대상 없음', 'info'],
  REVIEW_REQUIRED: ['추가 검토 필요', 'warning'],
} as const

const formatDate = (value: string | null) =>
  value
    ? new Intl.DateTimeFormat('ko-KR', { year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(value))
    : '게시일 미확인'

const formatDateTime = (value: string) =>
  new Intl.DateTimeFormat('ko-KR', { month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value))

const formatBytes = (value: number | null) =>
  value == null ? '크기 미확인' : value < 1024 * 1024 ? `${Math.ceil(value / 1024)} KB` : `${(value / 1024 / 1024).toFixed(1)} MB`

function getChangeImpact(detail: DocumentDetail, value: NonNullable<DocumentDetail['analysis']>['favorableOrNot']) {
  if (detail.changeType === 'NEW_DOCUMENT') {
    return { label: '비교 대상 없음', tone: 'info', description: '처음 확인된 문서로 이전 버전이 없어요.' }
  }
  if (detail.changeType === 'UNCHANGED_DOCUMENT') {
    return { label: '변경 없음', tone: 'neutral', description: '이전 확인 이후 문서 내용이 달라지지 않았어요.' }
  }
  const [label, tone] = favorability[value]
  return { label, tone, description: '이전 버전과 비교했을 때 회사에 미치는 영향이에요.' }
}

function proposalHeading() {
  return '우리 회사가 주목할 공고 포인트'
}

const strategyDecision = {
  GO: ['지원 권장', 'success'],
  CONDITIONAL_GO: ['조건부 지원 권장', 'warning'],
  HOLD: ['판단 보류', 'warning'],
  NO_GO: ['지원 비권장', 'danger'],
} as const
const strategyProjectHeading = {
  GO: '추천 세부 과제',
  CONDITIONAL_GO: '추천 세부 과제',
  HOLD: '과제 확정 조건',
  NO_GO: '재검토 조건',
} as const

const isProposalSummary = (title: string) =>
  /(?:^|[>·\s])(?:요약문|요약서|사업\s*요약|제안\s*요약)(?:$|[>·\s])/u.test(title)

const formatProposalDraftBody = (body: string) =>
  body.replace(
    /['"]?\[회사 확인 필요:\s*(.*?)\]['"]?(?:\s*(?:으로|로)\s*보완하겠습니다)?/gu,
    (_, item: string) => `${item.trim()}에 관한 내용은 회사 내부 검토 후 확정이 필요합니다.`,
  )
  .replace(/\.\s*\./gu, '.')
type RunFilter = 'ALL' | number

function RunPicker({ runs, value, onChange }: {
  runs: MonitoringRun[]
  value: RunFilter | null
  onChange: (value: RunFilter) => void
}) {
  const latest = runs[0]
  const choices: { id: RunFilter, title: string, run?: MonitoringRun }[] = [
    { id: 'ALL', title: '전체 실행 결과' },
  ]
  if (typeof value === 'number' && value !== latest?.runId) {
    choices.push({ id: value, title: `선택한 실행 #${value}`, run: runs.find(run => run.runId === value) })
  }
  if (latest) choices.push({ id: latest.runId, title: '최근 실행 결과', run: latest })
  return (
    <DocumentPicker
      name="run"
      label="표시할 실행"
      value={value}
      onChange={onChange}
      choices={choices.map(({ id, title, run }) => ({
        id, title, icon: id === 'ALL' ? Layers : Clock3,
        description: id === 'ALL' ? '모든 실행에서 감지된 게시글'
          : run ? `${formatDateTime(run.requestedAt)} · 소스 ${run.totalSourceCount}개 · ${run.detectedDocumentCount}건`
            : '선택한 실행에서 감지된 게시글',
      }))}
    />
  )
}

type DocumentSort = 'LATEST' | 'OPPORTUNITY_SCORE'

function DocumentPicker<T extends string | number>({ name, label, value, choices, onChange }: {
  name: 'run' | 'sort'
  label: string
  value: T | null
  choices: { id: T, title: string, icon: LucideIcon, description?: string }[]
  onChange: (value: T) => void
}) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const selected = choices.find(choice => choice.id === value)
  const SelectedIcon = name === 'sort' ? ArrowDownWideNarrow : selected?.icon ?? Clock3
  const optionsId = `document-${name}-options`

  useEffect(() => {
    if (!open) return
    if (trigger.current?.matches(':focus-visible')) {
      root.current?.querySelector<HTMLButtonElement>('.document-picker__option[aria-pressed=true]')?.focus()
    }
    const dismiss = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', dismiss)
    return () => document.removeEventListener('pointerdown', dismiss)
  }, [open])

  function close() {
    setOpen(false)
    trigger.current?.focus()
  }

  return (
    <div
      className={`document-picker ${name}-picker`}
      ref={root}
      onBlur={event => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false)
      }}
      onKeyDown={event => {
        if (event.key === 'Escape' && open) {
          event.preventDefault()
          close()
        }
        if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
        event.preventDefault()
        if (!open) {
          setOpen(true)
          return
        }
        const options = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('.document-picker__option'))
        const index = options.indexOf(event.target as HTMLButtonElement)
        const next = event.key === 'ArrowDown' ? index + 1 : index < 1 ? options.length - 1 : index - 1
        options[next % options.length]?.focus()
      }}
    >
      <button
        ref={trigger}
        type="button"
        className={`document-picker__trigger ${name}-select${value === 'OPPORTUNITY_SCORE' ? ' active' : ''}`}
        aria-expanded={open}
        aria-controls={optionsId}
        disabled={value === null}
        onClick={() => setOpen(!open)}
      >
        <SelectedIcon size={16} aria-hidden="true" />
        {selected?.title ?? '실행 불러오는 중'}
        <ChevronDown size={15} aria-hidden="true" />
      </button>
      <div id={optionsId} className="document-picker__options" role="group" aria-label={label} hidden={!open}>
        {choices.map(({ id, title, icon: Icon, description }) => (
          <button
            key={id}
            type="button"
            className="document-picker__option"
            aria-pressed={value === id}
            onClick={() => { close(); onChange(id) }}
          >
            <Icon size={17} aria-hidden="true" />
            <span>{title}{description && <small>{description}</small>}</span>
            {value === id && <Check size={16} strokeWidth={2.5} aria-hidden="true" />}
          </button>
        ))}
      </div>
    </div>
  )
}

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
          <div className="document-list">
            {documents.map((item) => (
              <div className="document-row-shell" key={item.detectionId}>
              <button className="document-row" onClick={() => { setSelectedId(item.detectionId); setSelectedVersionId(item.versionId); setBookmarkError('') }}>
                <div className="document-row__org">
                  <span className="document-row__org-icon" aria-hidden="true">
                    <Landmark size={21} strokeWidth={1.75} />
                  </span>
                  <span><strong>{item.organizationName}</strong><small>{item.boardName}</small></span>
                </div>
                <div className="document-row__title">
                  <strong>{item.title}</strong>
                  <span>
                    <Badge tone={item.changeType === 'UPDATED_DOCUMENT' ? 'warning' : item.changeType === 'NEW_DOCUMENT' ? 'info' : 'neutral'}>
                      {changeLabel[item.changeType]}
                    </Badge>
                    <AnalysisActionBadge action={item.analysisAction} />
                    <small><Paperclip size={13} />{item.attachmentCount}개</small>
                  </span>
                </div>
                <div className="document-row__importance">
                  {item.opportunityPriority ? (
                    <>
                      <Badge tone={opportunityPriority[item.opportunityPriority][1]}>
                        {opportunityPriority[item.opportunityPriority][0]}
                      </Badge>
                      {item.opportunityScore != null && <span className="document-row__score">{item.opportunityScore}점</span>}
                    </>
                  ) : <Badge tone={analysisStatusPresentation(item.analysisStatus).tone}>
                    {analysisStatusPresentation(item.analysisStatus).label}
                  </Badge>}
                </div>
                <time>{formatDateTime(item.lastCheckedAt)}</time>
              </button>
              <button className={`bookmark-button${bookmarkIds.includes(item.versionId) ? ' active' : ''}`}
                disabled={!bookmarkReady || savingIds.includes(item.versionId)}
                aria-pressed={bookmarkIds.includes(item.versionId)}
                aria-label={`${item.title} ${bookmarkIds.includes(item.versionId) ? '저장 해제' : '저장'}`}
                title={bookmarkIds.includes(item.versionId) ? '저장 해제' : '게시글 저장'}
                onClick={() => void toggleBookmark(item.versionId)}>
                <Bookmark size={18} strokeWidth={1.7} fill={bookmarkIds.includes(item.versionId) ? 'currentColor' : 'none'} />
              </button>
              </div>
            ))}
          </div>
        )}
        <Pagination page={page} totalPages={pages} onChange={setPage} />
      </section>

      {selectedId && selectedVersionId && <DocumentDrawer key={selectedId} detectionId={selectedId} onClose={() => { setSelectedId(null); void load() }}
        bookmarked={bookmarkIds.includes(selectedVersionId)} bookmarkPending={!bookmarkReady || savingIds.includes(selectedVersionId)}
        bookmarkError={bookmarkError} onToggleBookmark={() => void toggleBookmark(selectedVersionId)} />}
    </div>
  )
}

function DocumentDrawer({ detectionId, onClose, bookmarked, bookmarkPending, bookmarkError, onToggleBookmark }: {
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
        {loading ? <Loading label="문서 내용을 정리하고 있어요" /> : detail && <DocumentContent detail={detail} similarNotices={similarNotices} similarLoading={similarLoading} />}
      </aside>
    </div>
  )
}

function opportunityExplanation(reason: string) {
  // Older analyses saved the scoring arithmetic as the final sentence.
  return companyWording(reason)
    .replace(/\s*세부 점수의 합은 \d+점이지만 (.+?) 실행 가능성을 \d+점으로 제한했습니다\.$/, ' $1 실행에 제약이 있습니다.')
    .replace(/\s*산업과 과업 중 일치 근거가 없는 항목이 있어 회사 적합도를 \d+점으로 제한했습니다\.$/, '')
    .replace(/\s*행사·홍보·교류 기회만 확인되어 사업 매력도를 \d+점으로 제한했습니다\.$/, ' 지원은 행사·홍보·교류 기회에 한정됩니다.')
    .replace('신청 마감일을 명확히 확인하지 못해 기한 미확인 상태입니다.', '신청 마감일이 명확하지 않아 남은 기간을 계산할 수 없습니다.')
}

function AnalysisHeading({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <header className="analysis-heading">
      <h3><Icon size={20} aria-hidden="true" />{title}</h3>
      {children}
    </header>
  )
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

function OpportunityScore({ opportunity }: { opportunity: NonNullable<DocumentAnalysis['opportunity']> }) {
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

function DocumentContent({ detail, similarNotices, similarLoading }: { detail: DocumentDetail; similarNotices: SimilarNoticeResult | null; similarLoading: boolean }) {
  const [activeDetailTab, setActiveDetailTab] = useState<'SUMMARY' | 'ANALYSIS' | 'PROPOSAL' | 'SIMILAR'>('SUMMARY')
  const analysis = detail.analysis
  const analysisNotice = missingAnalysisNotice(detail)
  const applicationExpired = isApplicationExpired(detail.analysis)
  const eligible = analysis
    ? analysis.proposal.documentType === 'GENERAL_NOTICE'
      ? ['신청 대상 아님', 'neutral'] as const
      : applicationExpired ? ['지원 불가능', 'danger'] as const : eligibility[analysis.eligibility]
    : null
  const changeImpact = analysis ? getChangeImpact(detail, analysis.favorableOrNot) : null
  const proposalSections = (analysis?.proposal.sections ?? [])
    .filter((section) => !['공고 해석', '현재 정보로 확인되지 않은 부분'].includes(section.title))
  const insightTitles = ['우리 회사와 연결되는 부분', '이 공고에서 중요하게 볼 점']
  const hasNoticeInsights = proposalSections.length === 2
    && proposalSections.every((section, index) => section.title === insightTitles[index])
  const proposalDraft = analysis?.proposal
  const showProposalTab = Boolean(proposalDraft)
  const showProposalWriter = proposalDraft?.draftStatus === 'READY'
    && Boolean(proposalDraft.preparation || proposalDraft.draftSections.length > 0)
  const proposalSummary = proposalDraft?.draftSections.find((section) => isProposalSummary(section.title))
  const proposalWritingSections = proposalDraft?.draftSections.filter((section) => !isProposalSummary(section.title)) ?? []
  const proposalUnavailableReason = analysis && proposalDraft
    ? companyWording(getProposalUnavailableReason(detail, analysis))
    : ''
  const meetingAgenda = visibleMeetingAgenda(proposalDraft?.preparation?.meetingAgenda)
  const preparation = proposalDraft?.preparation
  const capabilities = companyCapabilities(preparation?.strategy.capabilityMatches)
  const hasLegacyCapabilities = (preparation?.strategy.capabilityMatches?.length ?? 0) > capabilities.length
  useEffect(() => {
    setActiveDetailTab('SUMMARY')
  }, [detail.detectionId])


  return (
    <div className="document-detail">
      <header className="document-detail__header">
        <div className="document-kicker"><span>{detail.organizationName}</span><i />{detail.boardName}</div>
        <h2>{detail.title}</h2>
        <div className="document-meta">
          <span><CalendarDays size={15} />{formatDate(detail.publishedAt)}</span>
          <Badge tone={detail.changeType === 'UPDATED_DOCUMENT' ? 'warning' : detail.changeType === 'NEW_DOCUMENT' ? 'info' : 'neutral'}>{changeLabel[detail.changeType]}</Badge>
          <AnalysisActionBadge action={detail.analysisAction} />
          <span>마지막 확인 {formatDateTime(detail.lastCheckedAt)}</span>
        </div>
        {detail.analysisAction === 'REANALYZING' && <p role="status">재분석이 끝날 때까지 이전 분석 결과를 표시합니다.</p>}
        {detail.analysisAction === 'REANALYSIS_FAILED' && <p role="status">재분석에 실패해 이전 분석 결과를 표시합니다.</p>}
      </header>

      <nav className="detail-tabs detail-tabs--summary" aria-label="문서 상세 보기">
        <button aria-pressed={activeDetailTab === 'SUMMARY'} className={activeDetailTab === 'SUMMARY' ? 'active' : ''} onClick={() => setActiveDetailTab('SUMMARY')}>사업 요약</button>
        <button aria-pressed={activeDetailTab === 'ANALYSIS'} className={activeDetailTab === 'ANALYSIS' ? 'active' : ''} onClick={() => setActiveDetailTab('ANALYSIS')}>공고 분석</button>
        {showProposalTab && <button aria-pressed={activeDetailTab === 'PROPOSAL'} className={activeDetailTab === 'PROPOSAL' ? 'active' : ''} onClick={() => setActiveDetailTab('PROPOSAL')}>사업 제안</button>}
        {analysis && <button aria-pressed={activeDetailTab === 'SIMILAR'} className={activeDetailTab === 'SIMILAR' ? 'active' : ''} onClick={() => setActiveDetailTab('SIMILAR')}>유사 공고 비교{!similarLoading && similarNotices && ` ${similarNotices.similarNotices.length}`}</button>}
      </nav>

      {activeDetailTab === 'SUMMARY' ? <BusinessSummary detail={detail} /> : analysis ? (
        <>
          {activeDetailTab === 'ANALYSIS' ? (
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
                <h4>지원 가능성 <Badge tone={eligible![1]}>{eligible![0]}</Badge></h4>
                <p>우리 회사 정보와 공고의 신청 조건을 비교했어요.</p>
              </section>
              <section className="insight-card">
                <h4>변경 영향 <Badge tone={changeImpact!.tone}>{changeImpact!.label}</Badge></h4>
                <p>{changeImpact!.description}</p>
              </section>
            </div>
          </section>
          <section className="analysis-panel notice-insights">
            <AnalysisHeading icon={Lightbulb} title={proposalHeading()} />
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
          ) : activeDetailTab === 'PROPOSAL' && proposalDraft ? (
            <section className="detail-section proposal-draft-panel">
              {proposalDraft.preparation ? (
                <div className="proposal-preparation">
                  <details className="preparation-block preparation-block--collapsible" id="proposal-agenda">
                    <summary className="preparation-block__header"><span>02</span><div><h4>회의 안건</h4><p>제안서 작성 전에 관계자들과 먼저 결정할 내용입니다.</p></div><em>{meetingAgenda.length}건 <ChevronDown size={16} /></em></summary>
                    {meetingAgenda.length === 0 && <p className="preparation-empty">별도로 정리된 회의 안건이 없습니다.</p>}
                    <ol className="meeting-agenda">
                      {meetingAgenda.map((agenda) => <li key={agenda}>{agenda}</li>)}
                    </ol>
                  </details>
                  <section className="preparation-block strategy-one-page" id="proposal-strategy">
                    <div className="preparation-block__header"><span>01</span><div><h4>제안 전략 한 장 <em className="ai-recommendation-label">AI 제안</em></h4><p>공고 근거와 우리 회사 정보를 바탕으로 제안한 방향이며 담당자 확정이 필요합니다.</p></div></div>
                    {proposalDraft.preparation.strategy.decision ? (
                      <>
                        <div className="strategy-decision">
                          <Badge tone={strategyDecision[proposalDraft.preparation.strategy.decision][1]}>{strategyDecision[proposalDraft.preparation.strategy.decision][0]}</Badge>
                          <p>{companyWording(proposalDraft.preparation.strategy.decisionReason)}</p>
                        </div>
                        <div className="strategy-project">
                          <small>{strategyProjectHeading[proposalDraft.preparation.strategy.decision]}</small>
                          <h5>{proposalDraft.preparation.strategy.recommendedProject}</h5>
                        </div>
                        <div className="strategy-roles">
                          <div><strong>추천 참여 방식</strong><p>{proposalDraft.preparation.strategy.recommendedParticipation}</p></div>
                          <div><strong>조건 미충족 시 대안</strong><p>{proposalDraft.preparation.strategy.alternativeParticipation}</p></div>
                        </div>
                        <details className="strategy-supporting-details">
                          <summary>기업 역량·활용 방향 및 지원 중단 기준 보기 <ChevronDown size={15} /></summary>
                          <div className="strategy-capabilities">
                            <h6>기업 역량과 활용 방향</h6>
                            {capabilities.map((item) => (
                              <div key={item.companyEvidenceId}><p><span>회사 역량·사례</span>{item.confirmedFact}</p><p><span>공고 활용 방향</span>{item.strategicInterpretation}</p></div>
                            ))}
                            {hasLegacyCapabilities && (
                              <p className="strategy-capability-note">이전 분석은 회사 역량과 공고 조건을 구분하지 않아 해당 항목을 표시하지 않습니다. 다음 모니터링에서 새 사업 제안이 생성되면 확인할 수 있습니다.</p>
                            )}
                            {!capabilities.length && !hasLegacyCapabilities && (
                              <p className="strategy-capability-note">이 공고와 연결해 제시할 회사 역량·사례가 확인되지 않았습니다.</p>
                            )}
                          </div>
                          <div className="strategy-stop">
                            <h6>지원 중단 기준</h6>
                            {proposalDraft.preparation.strategy.stopCriteria?.map((item) => (
                              <article key={item.condition}><span>{item.type === 'OFFICIAL_REQUIREMENT' ? '공고 필수조건' : 'AI 내부 권장 기준'}</span><strong>{item.condition}</strong><p>{item.rationale}</p></article>
                            ))}
                          </div>
                        </details>
                      </>
                    ) : (
                      <p className="strategy-upgrade-notice">다음 모니터링 실행에서 참여 의사결정 중심의 새 전략으로 갱신됩니다.</p>
                    )}
                  </section>
                </div>
              ) : proposalDraft.draftSections.length > 0 ? (
                <>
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
                </>
              ) : (
                <p className="proposal-draft-empty">
                  {applicationExpired
                    ? '접수기한이 지나 제안 준비안을 생성하지 않았습니다. 향후 재공고 여부를 확인해 주세요.'
                    : proposalDraft.draftStatus === 'GENERATING'
                      ? detail.analysisPending
                        ? '공고 분석은 완료되었습니다. 사업 제안을 별도로 준비하고 있으며 완료되면 이 화면이 자동으로 갱신됩니다.'
                        : '사업 제안 준비가 종료되었지만 결과를 저장하지 못했습니다. 원문을 확인하거나 다시 모니터링해 주세요.'
                      : proposalUnavailableReason}
                </p>
              )}
            </section>
          ) : activeDetailTab === 'SIMILAR' ? (
            <SimilarNoticeComparison currentId={detail.detectionId} result={similarNotices} loading={similarLoading} currentTitle={detail.title} currentOriginalUrl={detail.originalUrl} />
          ) : null}
        </>
      ) : (
        <div className={analysisNotice.pending ? undefined : 'analysis-failure'}>
          <EmptyState icon={analysisNotice.pending ? <Sparkles /> : <FileWarning />}
            title={analysisNotice.title}
            description={analysisNotice.description} />
        </div>
      )}

      {showProposalWriter && <ProposalWriter key={detail.detectionId} detectionId={detail.detectionId} active={activeDetailTab === 'PROPOSAL'} expired={applicationExpired} />}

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

function SimilarNoticeComparison({ currentId, result, loading, currentTitle, currentOriginalUrl }: { currentId: number; result: SimilarNoticeResult | null; loading: boolean; currentTitle: string; currentOriginalUrl: string }) {
  const [selectedIndex, setSelectedIndex] = useState(0)
  const [expandedCell, setExpandedCell] = useState<{ title: string; content: string } | null>(null)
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
  const legalReview = selected.legalReview ?? {
    overallStatus: 'REVIEW_REQUIRED' as const,
    summary: '현재 저장된 비교 결과에는 법률 위험 분석이 없어 추가 확인이 필요합니다.',
    checks: [
      ['DUPLICATE_SUPPORT', '중복지원'],
      ['COST_DOUBLE_COUNTING', '사업비·인건비 중복계상'],
      ['RESULT_IP_REUSE', '성과물·지식재산 재사용'],
      ['CONFIDENTIALITY', '비밀정보·영업비밀'],
      ['PROPOSAL_TEXT_REUSE', '제안서 문장·자료 재사용'],
    ].map(([type, label]) => ({
      type,
      label,
      status: 'REVIEW_REQUIRED' as const,
      finding: '원문 기반 분석 결과를 아직 확인하지 못했습니다.',
      evidence: '',
    })),
    disclaimer: '공고 원문 기반의 사전 위험 점검이며 법률 자문이 아닙니다. 최종 신청 전 공고 담당기관과 법무·재무 담당자의 확인이 필요합니다.',
  }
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
        <label className="similar-notice-select"><span>비교할 공고</span><select value={selectedIndex} onChange={(event) => setSelectedIndex(Number(event.target.value))}>{result.similarNotices.map((notice, index) => <option key={notice.detectionId} value={index}>{notice.title}</option>)}</select></label>
      )}
      <div className="similar-comparison-table-wrap">
        <table className="similar-comparison-table">
          <thead><tr><th>비교 항목</th><th><ComparisonNoticeHeader label="현재 공고" title={currentTitle} url={currentOriginalUrl} /></th><th><ComparisonNoticeHeader label="유사 공고" title={selected.title} url={selected.originalUrl} /></th></tr></thead>
          <tbody>{rows.map((row) => <tr key={row.label}><th>{row.label}</th><td><ExpandableComparisonCell content={row.current} onExpand={() => setExpandedCell({ title: ['현재 공고', row.label].join(' · '), content: row.current })} /></td><td><ExpandableComparisonCell content={row.similar} onExpand={() => setExpandedCell({ title: ['유사 공고', row.label].join(' · '), content: row.similar })} /></td></tr>)}</tbody>
        </table>
      </div>

      <section className="legal-review">
        <LegalPairInsightPanel key={`${currentId}-${selected.detectionId}`} currentId={currentId} similarId={selected.detectionId} review={selected.legalReview} />
        <div className="legal-review__check-list">{legalReview.checks.map((check) => {
          const findings = splitLegalComparison(formatLegalFinding(check.finding))
          const evidence = splitLegalComparison(check.evidence)
          return <details key={check.type}><summary><strong>{check.label}</strong><span aria-hidden="true"><ChevronDown size={15} /></span></summary><div className="legal-review__detail"><div className="legal-review__sources"><section><small>현재 공고</small><p>{normalizeLegalNarrative(findings.current)}</p>{evidence.current && <blockquote><b>관련 원문</b><ExpandableComparisonCell content={evidence.current} onExpand={() => setExpandedCell({ title: '현재 공고 원문 근거', content: evidence.current })} /></blockquote>}</section><section><small>유사 공고</small><p>{normalizeLegalNarrative(findings.similar)}</p>{evidence.similar && <blockquote><b>관련 원문</b><ExpandableComparisonCell content={evidence.similar} onExpand={() => setExpandedCell({ title: '유사 공고 원문 근거', content: evidence.similar })} /></blockquote>}</section></div></div></details>
        })}</div>
        <p className="legal-review__disclaimer">{legalReview.disclaimer}</p>
      </section>
      {expandedCell && <ComparisonCellDialog title={expandedCell.title} content={expandedCell.content} onClose={() => setExpandedCell(null)} />}
    </section>
  )
}

function ComparisonNoticeHeader({ label, title, url }: { label: string; title: string; url: string }) {
  return <div className="comparison-notice-header"><small>{label}</small><strong>{title}</strong><a href={url} target="_blank" rel="noreferrer">원문 보기<ExternalLink size={13} /></a></div>
}

function ExpandableComparisonCell({ content, onExpand }: { content: string; onExpand: () => void }) {
  const contentRef = useRef<HTMLParagraphElement>(null)
  const [overflowing, setOverflowing] = useState(false)

  useEffect(() => {
    const element = contentRef.current
    if (!element) return
    const measure = () => setOverflowing(element.scrollHeight > element.clientHeight + 1)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [content])

  return <div className="comparison-cell"><p ref={contentRef}>{content}</p>{overflowing && <button type="button" onClick={onExpand}>전체 보기</button>}</div>
}

function ComparisonCellDialog({ title, content, onClose }: { title: string; content: string; onClose: () => void }) {
  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [onClose])

  return <div className="comparison-dialog-backdrop" role="presentation" onMouseDown={onClose}><section className="comparison-dialog" role="dialog" aria-modal="true" aria-labelledby="comparison-dialog-title" onMouseDown={(event) => event.stopPropagation()}><header><div><small>전체 내용</small><h3 id="comparison-dialog-title">{title}</h3></div><button type="button" aria-label="닫기" onClick={onClose}><X size={20} /></button></header><div className="comparison-dialog__content">{content}</div><footer><button type="button" className="button button--primary" onClick={onClose}>확인</button></footer></section></div>
}

function LegalPairInsightPanel({ currentId, similarId, review }: { currentId: number; similarId: number; review: unknown }) {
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
  const labels: Record<string, string> = {
    DUPLICATE_SUPPORT: '중복지원', COST_DOUBLE_COUNTING: '사업비·인건비 중복계상',
    RESULT_IP_REUSE: '성과물·지식재산 재사용', CONFIDENTIALITY: '비밀정보·영업비밀',
    PROPOSAL_TEXT_REUSE: '제안서 문장·자료 재사용',
  }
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

function formatLegalFinding(value: string) {
  return value
    .replace(/\s*첨부\s*\d+개의\s*추출\s*텍스트가 없어 전체 자료 확인은 미완료입니다\./g, '')
    .replaceAll('자동 분석에서 이 항목의 검토 결과가 반환되지 않았습니다.', '검토가 완료되지 않았습니다. 원문을 확인해 주세요.')
    .replaceAll('자동 분석 중 오류가 발생하여 검토를 완료하지 못했습니다.', '검토 중 문제가 발생했습니다. 원문을 확인해 주세요.')
    .replaceAll('분석 결과의 근거를 원문과 대조하지 못해 판단을 보류했습니다.', '판단의 근거를 확인하지 못했습니다. 원문 확인이 필요합니다.')
    .replaceAll('관련 후보 문구를 찾았으나 의미를 자동 확정하지 못했습니다.', '관련 문구가 있으나, 제한 여부는 추가 확인이 필요합니다.')
    .trim()
}

function splitLegalComparison(value: string) {
  const normalized = value.trim().replace(/[“”]/g, '')
  if (!normalized) return { current: '', similar: '' }
  const currentPrefix = '현재 공고:'
  const similarPrefix = '유사 공고:'
  const similarIndex = normalized.indexOf(similarPrefix)
  if (normalized.startsWith(currentPrefix) && similarIndex >= 0) {
    return {
      current: normalized.slice(currentPrefix.length, similarIndex).trim(),
      similar: normalized.slice(similarIndex + similarPrefix.length).trim(),
    }
  }
  if (normalized.startsWith(currentPrefix)) {
    return { current: normalized.slice(currentPrefix.length).trim(), similar: '' }
  }
  if (normalized.startsWith(similarPrefix)) {
    return { current: '', similar: normalized.slice(similarPrefix.length).trim() }
  }
  return { current: normalized, similar: '' }
}

function getProposalUnavailableReason(detail: DocumentDetail, analysis: DocumentAnalysis) {
  const proposal = analysis.proposal
  if (proposal.documentType !== 'PROPOSAL_REQUEST') return proposal.draftReason

  const companyFit = analysis.opportunity?.dimensions.find(
    (dimension) => dimension.type === 'COMPANY_FIT',
  )?.score
  if (companyFit == null) return proposal.draftReason

  const hasAnalyzedAttachment = detail.attachments.some(
    (attachment) => attachment.parseStatus === 'COMPLETED',
  )
  const blockers: string[] = []
  if (companyFit < 61) {
    blockers.push(
      `회사 적합도는 ${companyFit}점으로 사업 제안 준비안 생성 기준인 61점에 미달했습니다.`,
    )
  }
  if (analysis.eligibility === 'INELIGIBLE') {
    blockers.push(
      '신청 자격 또는 접수기한 조건상 현재 회사가 신청할 수 없는 공고로 판정했습니다.',
    )
  }
  if (!hasAnalyzedAttachment) {
    blockers.push(
      '내용 분석이 완료된 첨부 양식이 없어 제출 요구사항의 원문 근거를 확인할 수 없습니다.',
    )
  }
  if (blockers.length === 0) return proposal.draftReason
  if (analysis.eligibility === 'REVIEW_REQUIRED') {
    blockers.push('신청 자격 중 아직 확인되지 않은 조건이 있습니다.')
  }
  blockers.push('따라서 현재 확인된 조건으로는 사업 제안 준비안을 생성할 수 없습니다.')
  return blockers.join(' ')
}
