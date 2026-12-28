import { useState, type FormEvent } from 'react'
import { ArrowRight, Eye, EyeOff } from 'lucide-react'
import { Navigate, useNavigate } from 'react-router-dom'
import { api, authStore } from '../api/client'
import { InlineError } from '../components/ui'
import Brand from '../components/Brand'

export default function LoginPage() {
  const navigate = useNavigate()
  const [loginId, setLoginId] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  if (authStore.get()) return <Navigate to="/monitoring" replace />

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setLoading(true)
    try {
      const result = await api.login(loginId, password)
      authStore.set(result.accessToken)
      navigate('/monitoring', { replace: true })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '로그인 정보를 다시 확인해 주세요.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="login-page">
      <Brand className="login-brand" />
      <section className="login-story" aria-labelledby="login-story-title">
        <h1 id="login-story-title">
          <span className="login-story__lead">흩어진 공공기관 공고를</span>
          우리 회사의 <strong>기회로.
            <svg viewBox="0 0 112 12" preserveAspectRatio="none" fill="none" aria-hidden="true">
              <path d="M1 9Q42 -1 109 5" pathLength="1" stroke="#8cbfff" strokeWidth="3.8" strokeLinecap="round" />
            </svg>
          </strong>
        </h1>
        <p>공고 수집부터 변화 감지, 맞춤 분석까지 한곳에서.</p>
      </section>
      <form className="login-card" onSubmit={submit} aria-labelledby="login-title">
        <div className="login-card__header">
          <h2 id="login-title">관리자 로그인</h2>
          <p>관리자 계정으로 로그인해 주세요.</p>
        </div>
        <label className="field">
          <span>아이디</span>
          <input autoFocus autoComplete="username" value={loginId} onChange={(e) => setLoginId(e.target.value)} placeholder="관리자 아이디" required />
        </label>
        <div className="field">
          <label htmlFor="login-password">비밀번호</label>
          <div className="login-password">
            <input id="login-password" type={showPassword ? 'text' : 'password'} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="비밀번호" required />
            <button type="button" onClick={() => setShowPassword((value) => !value)} aria-label="비밀번호 표시 전환" aria-pressed={showPassword}>
              {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </div>
        </div>
        {error && <InlineError message={error} />}
        <button type="submit" className="button button--primary button--large" disabled={loading}>
          {loading ? '확인하고 있어요...' : <>로그인 <ArrowRight size={18} /></>}
        </button>
        <p className="login-help">계정에 문제가 있다면 시스템 담당자에게 문의해 주세요.</p>
      </form>
    </main>
  )
}
