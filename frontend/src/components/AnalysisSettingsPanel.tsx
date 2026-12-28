import './AnalysisSettingsPanel.css'
import { useEffect, useState } from 'react'
import { Info, RefreshCw } from 'lucide-react'
import { api } from '../api/client'
import type { AnalysisSettings } from '../api/evaluationSettings'
import { InlineError, Loading } from './ui'

export default function AnalysisSettingsPanel() {
  const [settings, setSettings] = useState<AnalysisSettings | null>(null)
  const [retry, setRetry] = useState(0)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    api.getAnalysisSettings(controller.signal).then(result => {
      if (!controller.signal.aborted) setSettings(result)
    }).catch(reason => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '분석 설정을 불러오지 못했습니다.')
    })
    return () => controller.abort()
  }, [retry])

  async function toggle() {
    if (!settings || saving || error) return
    setSaving(true)
    setSaved(false)
    try {
      setSettings(await api.updateAnalysisSettings({ ...settings, reanalysisEnabled: !settings.reanalysisEnabled }))
      setSaved(true)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '설정을 저장하지 못했습니다. 현재 설정을 다시 확인해 주세요.')
    } finally {
      setSaving(false)
    }
  }

  const enabled = settings?.reanalysisEnabled ?? false
  return <section className="settings-surface analysis-preference">
    <div className="analysis-preference__row">
      <div className="settings-section-heading">
        <span className="settings-section-icon"><RefreshCw size={19} /></span>
        <div>
          <h2 id="reanalysis-heading">모니터링 시 AI 재분석</h2>
          <p id="reanalysis-description">수동·예약 모니터링을 실행할 때마다 변경 없는 공고도 다시 분석합니다.</p>
        </div>
      </div>
      {settings && <button type="button" className="analysis-switch" role="switch"
        aria-labelledby="reanalysis-heading" aria-describedby="reanalysis-description reanalysis-cost"
        aria-checked={enabled} disabled={saving || !!error} onClick={() => void toggle()}>
        {enabled ? 'ON' : 'OFF'}<span aria-hidden="true" />
      </button>}
    </div>
    {error ? <div className="settings-error"><InlineError message={error} /><button type="button" className="button button--secondary" onClick={() => {
      setError(''); setSettings(null); setRetry(value => value + 1)
    }}>다시 불러오기</button></div> : settings ? (
      <div className="analysis-preference__mode" role="status">
        <strong>{saving ? '저장 중…' : saved ? '저장했습니다' : '변경 시 자동 저장'}</strong>
        <span>{enabled ? '같은 공고도 매번 새로 분석합니다. 실패하면 이전 결과를 유지합니다.' : '기존 결과를 활용합니다. 신규·수정 공고, 분석 결과가 없거나 설정 변경으로 갱신이 필요한 공고는 분석합니다.'}</span>
      </div>
    ) : <Loading label="분석 설정을 불러오고 있습니다" />}
    <p className="analysis-preference__cost" id="reanalysis-cost"><Info size={16} aria-hidden="true" />재분석을 켜면 API 비용과 처리 시간이 늘어날 수 있습니다. 공고의 신규·수정·변경 없음 구분은 유지됩니다.</p>
  </section>
}
