import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowUpRight, Bot, Check, ChevronDown, Copy, Link2, RefreshCw, Send, Users } from 'lucide-react'
import { api } from '../api/client'
import type { TelegramConnection, TelegramRecipient, TelegramSettings } from '../api/types'
import { EmptyState, InlineError, Loading } from './ui'
import DeliveryDialog from './DeliveryDialog'
import { ChannelAutomation, ChannelRecipients, ChannelRecipient } from './DeliveryChannelPanel'

const telegramBotUrl = 'https://t.me/govInsight11_bot'
const messageOf = (e: unknown) => e instanceof Error ? e.message : '요청을 처리하지 못했습니다.'
const displayName = (recipient: TelegramRecipient) => recipient.name || recipient.chatId

type Editor = { index: number | null; recipient: TelegramRecipient }

export default function TelegramRecipients({ onSettingsChange, onNotify }: {
  onSettingsChange: (settings: TelegramSettings) => void
  onNotify: (message: string) => void
}) {
  const [settings, setSettings] = useState<TelegramSettings | null>(null)
  const [settingsError, setSettingsError] = useState('')
  const [settingsLoading, setSettingsLoading] = useState(true)
  const [connections, setConnections] = useState<Record<string, TelegramConnection>>({})
  const [busy, setBusy] = useState(false)
  const actionRef = useRef(false)
  const [actionError, setActionError] = useState('')
  const [showSettings, setShowSettings] = useState(false)
  const [setupFeedback, setSetupFeedback] = useState('')
  const [editor, setEditor] = useState<Editor | null>(null)
  const [removing, setRemoving] = useState<TelegramRecipient | null>(null)
  const [testing, setTesting] = useState<TelegramRecipient | null>(null)
  const recipients = settings?.recipients || []
  const activeCount = recipients.filter(r => r.enabled).length

  const loadSettings = useCallback(async () => {
    setSettingsLoading(true); setSettingsError('')
    try { const data = await api.getTelegramSettings(); setSettings(data); onSettingsChange(data); setConnections({}) }
    catch (e) { setSettingsError(messageOf(e)) }
    finally { setSettingsLoading(false) }
  }, [onSettingsChange])
  useEffect(() => { void loadSettings() }, [loadSettings])

  const runAction = async (action: () => Promise<void>) => {
    if (actionRef.current) return
    actionRef.current = true; setBusy(true); setActionError('')
    try { await action() } catch (e) { setActionError(messageOf(e)) }
    finally { actionRef.current = false; setBusy(false) }
  }
  const persist = async (nextRecipients: TelegramRecipient[], enabled = settings?.enabled || false) => {
    if (!settings) return
    const data = await api.updateTelegramSettings({
      version: settings.version, enabled, recipients: nextRecipients,
    })
    setSettings(data); onSettingsChange(data); setSettingsError(''); setConnections({})
  }
  const openSenderSettings = () => { setActionError(''); setSetupFeedback(''); setShowSettings(true) }
  const toggleDelivery = () => {
    if (!settings || actionRef.current) return
    if (!settings.enabled && !settings.botConfigured) { openSenderSettings(); return }
    void runAction(async () => {
      await persist(recipients, !settings.enabled)
      onNotify(settings.enabled ? '텔레그램 자동 발송을 껐어요.' : '텔레그램 자동 발송을 켰어요.')
    })
  }
  const refreshSender = () => void runAction(async () => {
    setSetupFeedback('')
    const data = await api.getTelegramSettings()
    setSettings(data); onSettingsChange(data); setConnections({})
    setSetupFeedback(data.botConfigured ? '봇 설정을 확인했어요. 테스트 메시지로 수신 여부를 확인해 주세요.' : '아직 봇이 설정되지 않았어요. 서비스 관리자에게 설정을 요청해 주세요.')
  })
  const saveEditor = () => void runAction(async () => {
    if (!editor) return
    const r = { ...editor.recipient, chatId: editor.recipient.chatId.trim(), name: editor.recipient.name.trim() }
    const next = editor.index === null ? [...recipients, r] : recipients.map((old, i) => i === editor.index ? r : old)
    await persist(next)
    setEditor(null); onNotify('수신자를 저장했어요.')
  })
  const check = (r: TelegramRecipient) => void runAction(async () => {
    const result = await api.checkTelegramConnection(r.chatId)
    setConnections(current => ({ ...current, [r.chatId]: result }))
  })
  const sendTest = () => void runAction(async () => {
    if (!testing) return
    const result = await api.sendTelegramTest(testing.chatId)
    if (!result.sent) { setActionError(result.message); return }
    setTesting(null)
    onNotify('메시지를 보냈어요.')
  })
  const copyBotLink = async () => {
    try {
      await navigator.clipboard.writeText(telegramBotUrl)
      onNotify('봇 링크를 복사했어요. 보고서를 받을 분에게 보내 주세요.')
    } catch {
      onNotify('복사하지 못했어요. 아래 봇 링크를 직접 복사해 주세요.')
    }
  }

  return <div className="delivery-embedded">
    {settingsError && <InlineError message={settingsError} />}
    {settingsLoading ? <Loading /> : !settings ? <section className="panel telegram-reload">
      <button className="button button--secondary" onClick={() => void loadSettings()}>설정 다시 불러오기</button>
    </section> : <div className="channel-panel">
      <ChannelAutomation channel="텔레그램" enabled={settings.enabled} busy={busy}
        setupHint={!settings.botConfigured ? '보내는 봇을 설정하면 켤 수 있어요.' : undefined} onToggle={toggleDelivery} onSettings={openSenderSettings} />
      <ChannelRecipients selected={activeCount} busy={busy}
        rows={recipients.map((r, i) => <ChannelRecipient key={r.chatId}
          name={r.name} address={r.chatId} enabled={r.enabled} busy={busy} icon={<Send size={18} />}
          onToggle={() => void runAction(async () => { await persist(recipients.map((old, n) => n === i ? { ...old, enabled: !old.enabled } : old)) })}
          onTest={() => { if (!settings.botConfigured) { openSenderSettings(); return } setActionError(''); setTesting(r) }}
          onEdit={() => { setActionError(''); setEditor({ index: i, recipient: { ...r } }) }}
          onDelete={() => { setActionError(''); setRemoving(r) }}
          feedback={connections[r.chatId] && <span className={connections[r.chatId].chatConnected ? 'telegram-connected' : 'telegram-check-error'}>{connections[r.chatId].chatConnected ? <><Check size={12} />연결 확인됨</> : connections[r.chatId].message}</span>}
          extraAction={<button type="button" className="icon-button" aria-label={displayName(r) + ' 연결 확인'} title="연결 확인" disabled={busy} onClick={() => { if (!settings.botConfigured) { openSenderSettings(); return } check(r) }}><Link2 size={16} /></button>} />)}
        onAdd={() => { setActionError(''); setEditor({ index: null, recipient: { name: '', chatId: '', enabled: true } }) }}>
        {actionError && !editor && !removing && !testing && !showSettings && <div className="telegram-action-error"><InlineError message={actionError} />
          <button className="button button--subtle" disabled={busy} onClick={() => { setActionError(''); void loadSettings() }}>설정 새로고침</button></div>}

        {recipients.length === 0 && <EmptyState icon={<Users />} title="보고서를 받을 사람을 추가하세요" description="텔레그램 봇에서 받은 채팅 ID를 등록하세요." />}
      </ChannelRecipients>
    </div>}

    {showSettings && <DeliveryDialog title="텔레그램 발송 설정" busy={busy} onClose={() => setShowSettings(false)}>
      <p className="email-setup-intro">{settings?.botConfigured ? '등록된 봇으로 선택한 사람에게 보고서를 보냅니다.' : '서비스 관리자가 서버에 텔레그램 봇을 설정하면 사용할 수 있어요.'}</p>
      <div className="delivery-provider"><span className="channel-recipient-avatar"><Bot size={22} /></span><div><strong>{settings?.botConfigured ? '보내는 봇 설정됨' : '아직 등록된 봇이 없어요'}</strong><p>받는 사람이 봇에서 시작(Start)을 눌러야 메시지를 받을 수 있어요.</p></div></div>
      <details className="email-setup-guide channel-setup-guide"><summary>수신자 등록 방법<ChevronDown size={14} /></summary>
        <div className="telegram-help-link">
          <span><Send size={15} />우리 봇</span>
          <a href={telegramBotUrl} target="_blank" rel="noopener noreferrer">t.me/govInsight11_bot<ArrowUpRight size={15} /></a>
          <button type="button" onClick={() => void copyBotLink()}><Copy size={14} />링크 복사</button>
        </div>
        <ol className="telegram-help-steps">
          <li><div><strong><span>봇 링크를 보내 주세요</span></strong><p>위의 <b>링크 복사</b>를 눌러 보고서를 받을 분에게 보내고, <b>시작(Start)</b>을 눌러 달라고 안내해 주세요.</p></div></li>
          <li><div><strong><span>채팅 ID를 전달받으세요</span></strong><p>봇이 답장으로 알려 주는 <b>‘내 채팅 ID’ 숫자</b>를 받아 주세요. 전화번호나 @아이디와는 달라요.</p></div></li>
          <li><div><strong><span>이름과 채팅 ID를 등록하세요</span></strong><p><b>수신자 추가</b>에서 입력하면 끝이에요. 받는 사람 목록의 체크박스로 보고서를 받을지 정할 수 있어요.</p></div></li>
        </ol>
        <p className="telegram-help-note">답장이 오지 않으면 서버가 켜져 있는지 확인한 뒤, 봇에게 <code>/start</code>를 다시 보내 주세요.</p>
        <p className="telegram-help-note">최대 20곳까지 등록할 수 있어요. 그룹은 봇을 초대한 뒤 그룹 채팅 ID를 등록해 주세요.</p>
      </details>
      {setupFeedback && <p className="email-setup-feedback" role="status">{setupFeedback}</p>}
      {actionError && <InlineError message={actionError} />}
      <footer className="email-setup-footer"><button type="button" className="button button--subtle" disabled={busy} onClick={() => setShowSettings(false)}>{settings?.botConfigured ? '완료' : '나중에'}</button>
        <button type="button" className="button button--secondary" disabled={busy} onClick={refreshSender}><RefreshCw size={14} />{busy ? '처리 중...' : '설정 상태 다시 확인'}</button>
        {settings?.botConfigured && !settings.enabled && <button type="button" className="button button--primary" disabled={busy} onClick={() => void runAction(async () => { await persist(recipients, true); setShowSettings(false); onNotify('텔레그램 자동 발송을 켰어요.') })}>자동 발송 켜기</button>}
      </footer>
    </DeliveryDialog>}

    {editor && <DeliveryDialog title={editor.index === null ? '수신자 추가' : '수신자 수정'} busy={busy} onClose={() => setEditor(null)}>
      <p className="channel-registration-hint">받는 사람이 <a href={telegramBotUrl} target="_blank" rel="noopener noreferrer">텔레그램 봇</a>에서 시작(Start)을 누르면 채팅 ID를 확인할 수 있어요.</p>
      <form onSubmit={e => { e.preventDefault(); saveEditor() }}>
        <div className="telegram-editor">
          <label>이름<input autoFocus value={editor.recipient.name} maxLength={100} placeholder="예: 김민수" disabled={busy}
            onChange={e => setEditor({ ...editor, recipient: { ...editor.recipient, name: e.target.value } })} /></label>
          <label>채팅 ID<input required value={editor.recipient.chatId} maxLength={100} placeholder="숫자 ID 또는 @채널이름"
            pattern="(-?[1-9][0-9]{0,19}|@[A-Za-z][A-Za-z0-9_]{4,31})" disabled={busy}
            onChange={e => setEditor({ ...editor, recipient: { ...editor.recipient, chatId: e.target.value } })} /></label>
        </div>
        {actionError && <InlineError message={actionError} />}
        <footer><button type="button" className="button button--subtle" disabled={busy} onClick={() => setEditor(null)}>취소</button>
          <button className="button button--primary" disabled={busy}>{busy ? '저장 중...' : '저장'}</button></footer>
      </form>
    </DeliveryDialog>}
    {removing && <DeliveryDialog title="수신자 삭제" busy={busy} onClose={() => setRemoving(null)}>
      <p><strong>{displayName(removing)}</strong>님을 수신자 목록에서 삭제할까요?</p>
      {actionError && <InlineError message={actionError} />}
      <footer><button className="button button--subtle" disabled={busy} onClick={() => setRemoving(null)}>취소</button>
        <button className="button button--primary" disabled={busy} onClick={() => void runAction(async () => {
          await persist(recipients.filter(r => r.chatId !== removing.chatId)); setRemoving(null); onNotify('수신자를 삭제했어요.')
        })}>삭제</button></footer>
    </DeliveryDialog>}
    {testing && <DeliveryDialog title="테스트 발송" busy={busy} onClose={() => setTesting(null)}>
      <div className="telegram-send-target"><strong>{displayName(testing)}</strong><span>{testing.chatId}</span></div>
      <p>이 수신자에게 테스트 메시지 한 건을 보냅니다.</p>
      {actionError && <InlineError message={actionError} />}
      <footer><button className="button button--subtle" disabled={busy} onClick={() => setTesting(null)}>취소</button>
        <button className="button button--primary" disabled={busy} onClick={() => void sendTest()}><Send size={15} />{busy ? '보내는 중...' : '보내기'}</button></footer>
    </DeliveryDialog>}
  </div>
}
