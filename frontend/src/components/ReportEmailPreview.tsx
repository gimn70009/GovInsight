import { useEffect, useRef, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import ReportBody from './ReportBody'

// Apply the policy before parsing any stored markup. The logo is embedded by the detail API.
const previewHead = `<!doctype html>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<style>
  body { margin: 0; overflow-wrap: anywhere; }
  @media (max-width: 480px) {
    [data-report-header] { padding: 18px 12px !important; }
    [data-report-header] h1 { font-size: 18px !important; text-wrap: balance; }
    [data-report-header] td:first-child { width: 116px !important; }
    [data-report-header] img { width: 116px !important; height: auto !important; }
    [data-report-header] td:last-child { font-size: 10px !important; padding-left: 4px !important; }
    [data-report-overview] { font-size: 12px !important; }
    [data-report-card-heading] { padding: 16px 12px !important; }
    [data-report-card-heading] h2 { font-size: 18px !important; text-wrap: pretty; }
    [data-business-summary-card] > tbody > tr > td:has(> [data-business-summary-table]) { padding: 12px 6px !important; }
    [data-business-summary-row] th, [data-business-review-row] th { width: 64px !important; padding: 12px 6px !important; }
    [data-business-summary-row] td, [data-business-review-row] > td { padding: 12px 8px !important; }
  }
  @media (max-width: 300px) {
    [data-report-header] { padding-inline: 8px !important; }
    [data-report-overview] { font-size: 11px !important; }
  }
</style>`

function EmailFrame({ html }: { html: string }) {
  const observer = useRef<ResizeObserver | null>(null)
  useEffect(() => () => observer.current?.disconnect(), [])

  function prepareFrame(frame: HTMLIFrameElement) {
    observer.current?.disconnect()
    const doc = frame.contentDocument
    if (!doc?.body) return
    // Keep original notices accessible without letting a link replace the preview.
    for (const link of doc.querySelectorAll<HTMLAnchorElement>('a[href]')) {
      const url = URL.parse(link.getAttribute('href') ?? '')
      if (!url || !['https:', 'http:'].includes(url.protocol) || url.username || url.password) {
        link.removeAttribute('href')
        continue
      }
      link.target = '_blank'
      link.rel = 'noopener noreferrer'
    }
    // Let the dialog own the only scrollbar, including after a viewport change.
    observer.current = new ResizeObserver(() => {
      frame.style.height = Math.ceil(doc.body.getBoundingClientRect().height) + 'px'
    })
    observer.current.observe(doc.body)
  }

  return <iframe className="delivery-email-frame" title="보고서 이메일 본문"
    sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox" referrerPolicy="no-referrer"
    srcDoc={previewHead + html} onLoad={event => prepareFrame(event.currentTarget)} />
}

export default function ReportEmailPreview({ html, body, sent }: {
  html?: string | null; body: string | null; sent: boolean
}) {
  const [expanded, setExpanded] = useState(false)
  if (!html?.trim()) return <details className="telegram-body-details">
    <summary>보고서 내용<ChevronDown size={14} /></summary>
    <ReportBody body={body || '본문이 없습니다.'} />
  </details>

  return <details className="telegram-body-details delivery-email-preview"
    onToggle={event => setExpanded(event.currentTarget.open)}>
    <summary>{sent ? '발송 메일 미리보기' : '메일 형식 미리보기'}<ChevronDown size={16} /></summary>
    {expanded && <EmailFrame html={html} />}
  </details>
}
