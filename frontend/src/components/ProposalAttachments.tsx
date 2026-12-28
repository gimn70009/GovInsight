import { useEffect, useRef, useState } from 'react'
import { Check, ChevronDown, FileText, Folder, RotateCw, Sparkles } from 'lucide-react'
import type { ProposalSource, ProposalTemplateInspection, SavedProposalDraft } from '../api/types'
import { displayTemplateText, proposalSourceKey as keyOf } from '../utils/proposalInspection'
import './proposalAttachments.css'

export function ProposalChoices({ titles, checked, disabled, onChange }: {
  titles: string[]
  checked: string[]
  disabled: boolean
  onChange: (titles: string[]) => void
}) {
  return <div className="draft-choices" role="group" aria-label="작성 항목">
    {titles.map(title => <label className="draft-select" key={title}>
      <span className="draft-check">
        <input type="checkbox" disabled={disabled} checked={checked.includes(title)}
          onChange={event => onChange(titles.filter(item => item === title ? event.target.checked : checked.includes(item)))} />
        <Check size={12} aria-hidden="true" />
      </span>
      {displayTemplateText(title)}
    </label>)}
  </div>
}

function FileName({ source }: { source: ProposalSource }) {
  const name = source.fileName
  const dot = name.lastIndexOf('.')
  return <span className="draft-name">
    {dot <= 0 ? name : <>{name.slice(0, dot)}<span className="draft-ext">{name.slice(dot)}</span></>}
    {source.attachmentName !== name && <small>{source.attachmentName}</small>}
  </span>
}

function RelatedNames({ source }: { source: ProposalSource }) {
  const names = source.relatedFileNames ?? []
  return names.length > 1 ? <details className="proposal-writer__related-files">
    <summary>같은 본문 파일 {names.length}개</summary>
    <ul>{names.map((name, index) => <li key={index}>{name}</li>)}</ul>
  </details> : null
}

type Props = {
  sources: ProposalSource[]
  saved: Map<string, SavedProposalDraft>
  inspections: Record<string, ProposalTemplateInspection>
  selected: string
  checked: string[]
  writing: boolean
  retrying: Set<string>
  moved: string
  select: (source: ProposalSource) => void
  retry: (source: ProposalSource) => void
  change: (titles: string[]) => void
  generate: () => void
}

export function ProposalAttachments({ sources, saved, inspections, selected, checked, writing, retrying,
  moved, select, retry, change, generate }: Props) {
  const [expanded, setExpanded] = useState(false)
  const movedButton = useRef<HTMLButtonElement>(null)
  const extra: ProposalSource[] = []
  const main: ProposalSource[] = []
  for (const source of sources) {
    const key = keyOf(source)
    if (inspections[key]?.status === 'NOT_WRITABLE' && !saved.has(key)) extra.push(source)
    else main.push(source)
  }
  useEffect(() => {
    if (moved && moved === selected && movedButton.current) {
      movedButton.current.focus({ preventScroll: true })
      movedButton.current.scrollIntoView({ block: 'nearest',
        behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' })
    }
  }, [moved, selected])

  function retryButton(source: ProposalSource, failed = false) {
    const busy = retrying.has(keyOf(source))
    const label = busy ? '분석 중' : failed ? '재시도' : '다시 분석'
    return <button type="button" className="draft-retry" disabled={writing || busy}
      aria-label={source.fileName + ' ' + label} onClick={() => retry(source)}>
      {busy ? <span className="draft-spinner" /> : <RotateCw size={14} />}
      {label}
    </button>
  }

  return <>
    {main.length > 0 && <div className="draft-list">
      {main.map(source => {
        const key = keyOf(source)
        const result = inspections[key]
        const ready = saved.has(key) || source.available && result?.status === 'WRITABLE'
        const open = selected === key && ready
        const failed = result?.status === 'UNAVAILABLE'
        const id = saved.has(key) ? 'draft-result' : 'draft-' + source.attachmentId + '-' + source.partIndex
        return <div key={key} className={'draft-entry' + (open ? ' draft-expanded' : '') + (moved === key ? ' draft-found' : '')}>
          {ready ? <button type="button" className="draft-line" aria-expanded={open} aria-controls={open ? id : undefined}
            ref={moved === key ? movedButton : undefined} disabled={writing} onClick={() => select(source)}>
            <FileName source={source} />
            {saved.has(key) && <span className="draft-saved"><Check size={14} />작성 완료</span>}
            <span className="draft-fold"><ChevronDown size={18} /></span>
          </button> : <div className="draft-line">
            <FileName source={source} />
            {!source.available ? <span className="draft-reason">{source.reason || '본문을 읽지 못했습니다.'}</span>
              : failed ? <span className="draft-status" role="status">
                {!retrying.has(key) && '분석 실패'}{retryButton(source, true)}
              </span> : <span className="draft-status draft-running" role="status"><span className="draft-spinner" />분석 중</span>}
          </div>}
          <RelatedNames source={source} />
          {open && !saved.has(key) && <div className="draft-work" id={id}>
            <ProposalChoices titles={result.sectionTitles} checked={checked} onChange={change} disabled={writing} />
            <button type="button" className="draft-create" disabled={writing || !checked.length} onClick={generate}>
              <Sparkles size={16} />{checked.length ? checked.length + '개 항목 ' : ''}초안 생성
            </button>
          </div>}
        </div>
      })}
    </div>}
    {extra.length > 0 && <div className="draft-drawer">
      <button type="button" className="draft-disclosure" aria-expanded={expanded}
        aria-controls="draft-more-files" onClick={() => setExpanded(value => !value)}>
        <span className="draft-folder"><Folder size={18} /></span>
        <span>작성란을 찾지 못한 파일</span><span className="draft-number">{extra.length}개</span>
        <span className="draft-fold"><ChevronDown size={18} /></span>
      </button>
      <div id="draft-more-files" hidden={!expanded}>
        {extra.map(source => <div key={keyOf(source)}>
          <div className="draft-extra">
            <span className="draft-extra-name"><FileText size={16} /><FileName source={source} /></span>
            {retryButton(source)}
          </div>
          <RelatedNames source={source} />
        </div>)}
      </div>
    </div>}
  </>
}
