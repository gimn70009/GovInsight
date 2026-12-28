import { Landmark, Bookmark, Paperclip } from 'lucide-react'
import type { DocumentDetection } from '../../api/types'
import { Badge } from '../ui'
import { analysisStatusPresentation } from '../../utils/analysisStatus'
import { opportunityPriority, formatDateTime } from '../../utils/documentPresentation'
import { AnalysisActionBadge, ChangeBadge } from './DocumentAnalysisUI'

interface DocumentListProps {
  documents: DocumentDetection[]
  bookmarkIds: number[]
  bookmarkReady: boolean
  savingIds: number[]
  onSelect: (item: DocumentDetection) => void
  onToggleBookmark: (versionId: number) => void
}

export function DocumentList({
  documents, bookmarkIds, bookmarkReady, savingIds, onSelect, onToggleBookmark,
}: DocumentListProps) {
  return (
    <div className="document-list">
      {documents.map((item) => {
        const bookmarked = bookmarkIds.includes(item.versionId)
        return (
          <div className="document-row-shell" key={item.detectionId}>
            <button className="document-row" onClick={() => onSelect(item)}>
              <div className="document-row__org">
                <span className="document-row__org-icon" aria-hidden="true">
                  <Landmark size={21} strokeWidth={1.75} />
                </span>
                <span><strong>{item.organizationName}</strong><small>{item.boardName}</small></span>
              </div>
              <div className="document-row__title">
                <strong>{item.title}</strong>
                <span>
                  <ChangeBadge type={item.changeType} />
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
            <button className={`bookmark-button${bookmarked ? ' active' : ''}`}
              disabled={!bookmarkReady || savingIds.includes(item.versionId)}
              aria-pressed={bookmarked}
              aria-label={`${item.title} ${bookmarked ? '저장 해제' : '저장'}`}
              title={bookmarked ? '저장 해제' : '게시글 저장'}
              onClick={() => onToggleBookmark(item.versionId)}>
              <Bookmark size={18} strokeWidth={1.7} fill={bookmarked ? 'currentColor' : 'none'} />
            </button>
          </div>
        )
      })}
    </div>
  )
}
