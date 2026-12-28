import { useEffect, useRef, useState } from 'react'
import { ArrowDownWideNarrow, type LucideIcon, Layers, Check, Clock3, ChevronDown } from 'lucide-react'
import type { MonitoringRun } from '../../api/types'
import { formatDateTime } from '../../utils/documentPresentation'

export type RunFilter = 'ALL' | number

export function RunPicker({ runs, value, onChange }: {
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

export function DocumentPicker<T extends string | number>({ name, label, value, choices, onChange }: {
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
