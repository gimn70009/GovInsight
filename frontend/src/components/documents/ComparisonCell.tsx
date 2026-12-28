import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'

export interface ExpandedCell {
  title: string
  content: string
}

export function ExpandableComparisonCell({ content, onExpand }: { content: string; onExpand: () => void }) {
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

  return (
    <div className="comparison-cell">
      <p ref={contentRef}>{content}</p>
      {overflowing && <button type="button" onClick={onExpand}>전체 보기</button>}
    </div>
  )
}

export function ComparisonCellDialog({ title, content, onClose }: ExpandedCell & { onClose: () => void }) {
  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [onClose])

  return (
    <div className="comparison-dialog-backdrop" role="presentation" onMouseDown={onClose}>
      <section className="comparison-dialog" role="dialog" aria-modal="true" aria-labelledby="comparison-dialog-title"
        onMouseDown={(event) => event.stopPropagation()}>
        <header>
          <div><small>전체 내용</small><h3 id="comparison-dialog-title">{title}</h3></div>
          <button type="button" aria-label="닫기" onClick={onClose}><X size={20} /></button>
        </header>
        <div className="comparison-dialog__content">{content}</div>
        <footer><button type="button" className="button button--primary" onClick={onClose}>확인</button></footer>
      </section>
    </div>
  )
}
