import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import type { ChangeType, DocumentDetection } from '../../api/types'
import { Badge } from '../ui'

const analysisActions = {
  CHECKING: ['분석 대상 확인 중', 'neutral'],
  ANALYZED: ['분석 완료', 'success'],
  REANALYZING: ['재분석 중', 'info'],
  REANALYZED: ['재분석 완료', 'success'],
  REUSED: ['기존 분석 활용', 'neutral'],
  REANALYSIS_FAILED: ['재분석 실패', 'warning'],
}

export function AnalysisActionBadge({ action }: { action: DocumentDetection['analysisAction'] }) {
  const presentation = action && analysisActions[action]
  return presentation ? <Badge tone={presentation[1]}>{presentation[0]}</Badge> : null
}

const changeLabel: Record<ChangeType, string> = {
  NEW_DOCUMENT: '신규',
  UPDATED_DOCUMENT: '수정',
  UNCHANGED_DOCUMENT: '변경 없음',
}

export function ChangeBadge({ type }: { type: ChangeType }) {
  const tone = type === 'UPDATED_DOCUMENT' ? 'warning' : type === 'NEW_DOCUMENT' ? 'info' : 'neutral'
  return <Badge tone={tone}>{changeLabel[type]}</Badge>
}

export function AnalysisHeading({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <header className="analysis-heading">
      <h3><Icon size={20} aria-hidden="true" />{title}</h3>
      {children}
    </header>
  )
}
