import { ExternalLink, Info } from 'lucide-react'
import type { ReactNode } from 'react'
import type { DocumentDetail, ProposalPreparationItem } from '../api/types'
import { evidenceAttachment, preferredEvidenceSource, submissionFileLabel, submissionPosition } from '../utils/businessSummary'

export function EmptyDocumentIcon() {
  return <svg aria-hidden="true" width="72" height="52" viewBox="0 0 72 52" fill="none"
    strokeLinecap="round" strokeLinejoin="round">
    <circle cx="36" cy="26" r="25" fill="#f0f6ff" />
    <path d="M40 9H26a4 4 0 0 0-4 4v26a4 4 0 0 0 4 4h20a4 4 0 0 0 4-4V19Z" fill="#fff" stroke="#92b6ed" strokeWidth="1.8" />
    <path d="M40 9v7a3 3 0 0 0 3 3h7" stroke="#92b6ed" strokeWidth="1.8" />
    <path d="M31 29h10" stroke="#6594d9" strokeWidth="2.6" />
    <path d="M10 12v6m-3-3h6m48 19v4m-2-2h4" stroke="#bad2f7" strokeWidth="1.7" />
  </svg>
}

export function EvidenceFile({ source: original, detail, participation = false, children }: {
  source: ProposalPreparationItem['source']
  detail: DocumentDetail
  participation?: boolean
  children?: ReactNode
}) {
  if (!original) return null
  const source = preferredEvidenceSource(original, detail.attachments)
  const file = evidenceAttachment({ source }, detail.attachments)
  const name = source.origin === 'NOTICE_BODY' ? '공고 본문' : source.attachmentName || '첨부 문서'
  const { extension, title } = submissionFileLabel(name, file?.fileExtension)
  const { page } = submissionPosition(source)
  return <div className="business-summary__evidence-file">
    <strong>원문 근거</strong>
    {children}
    <div className="business-summary__evidence-info">
      <span className="business-summary__evidence-icon" data-extension={extension}>
        <svg width="46" height="54" viewBox="0 0 46 54" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" aria-hidden="true">
          <path d="M28 2H7a5 5 0 0 0-5 5v40a5 5 0 0 0 5 5h28a5 5 0 0 0 5-5V14Z" />
          <path d="M28 2v9a3 3 0 0 0 3 3h9" />
          <path strokeWidth="2.5" strokeLinecap="round" d="M10 21h20M10 27h14" />
        </svg>
        {extension && <span>{extension}</span>}
      </span>
      <div title={name}>
        <small className="business-summary__evidence-location">
          {page ? <strong>{page}</strong> : <>
            <Info size={17} fill="#df8b11" color="#fff" aria-hidden="true" />
            쪽수를 찾지 못했어요
          </>}
        </small>
        <b>{title}</b>
      </div>
    </div>
    {file && <a href={file.downloadUrl} target="_blank" rel="noreferrer">
      첨부파일 바로가기<ExternalLink size={15} aria-hidden="true" />
    </a>}
    {!file && !participation && <blockquote>{source.excerpt}</blockquote>}
    {!file && participation && source.origin === 'ATTACHMENT' && <small>첨부파일 링크를 확인할 수 없어요.</small>}
  </div>
}
