import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import ts from 'typescript'

function loadComponent(name) {
  const url = new URL(`../src/components/${name}.tsx`, import.meta.url)
  const compiled = ts.transpileModule(readFileSync(url, 'utf8'), {
    compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
  }).outputText
  const loaded = { exports: {} }
  const require = createRequire(url)
  runInNewContext(compiled, {
    require: id => id.startsWith('./') ? loadComponent(id.slice(2)) : require(id),
    module: loaded, exports: loaded.exports,
  })
  return loaded.exports
}
const { BusinessTypeRow } = loadComponent('BusinessTypeRow')
const render = (businessType, analysisPending = false) => renderToStaticMarkup(
  createElement(BusinessTypeRow, { detail: { businessType, analysisPending } }),
)

test('all 12 notice natures use the same illustrated row as business types', () => {
  const notices = {
    RESULT: '일반 공고 · 결과 발표', REGULATION: '지침·규정 안내', AWARD: '포상·표창 모집',
    DESIGNATION_RECRUITMENT: '지정 모집', GENERAL: '일반 공고', CONTEST: '공모전·경진대회',
    DEMAND_SURVEY: '사전 수요조사', ADMINISTRATIVE: '행정처분·승인', BRIEFING: '설명회·행사 안내',
    SUPPORT: '지원사업 모집', OPERATOR: '수행·운영기관 모집', PROCUREMENT: '입찰·용역',
  }
  const drawings = new Set()
  for (const [code, label] of Object.entries(notices)) {
    const html = render({ status: 'NOT_APPLICABLE', noticeNature: { code, label } }, true)
    assert.ok(html.includes(`class="business-summary__type-label">${label}</strong>`))
    assert.match(html, /aria-hidden="true"><svg/)
    assert.equal(html.match(/<svg/g).length, 1)
    assert.doesNotMatch(html, /확인 필요|분석 중|해당 없음/)
    drawings.add(html.match(/<svg.*<\/svg>/)[0])
  }
  assert.equal(drawings.size, 12)
})

test('a primary activity takes precedence over a notice role', () => {
  const html = render({ status: 'CLASSIFIED', code: 'ADOPTION', details: ['추가 교육 제공'],
    noticeNature: { code: 'SUPPORT', label: '지원사업 모집' } })
  assert.match(html, /설비·시스템 도입/)
  assert.doesNotMatch(html, /추가 교육 제공|지원사업 모집/)
  assert.match(html, /aria-hidden="true"><svg/)
  assert.equal(html.match(/<svg/g).length, 1)
  assert.doesNotMatch(render(null, true), /<svg/)
  assert.doesNotMatch(render({ status: 'REVIEW_REQUIRED' }), /<svg/)
})

test('all 25 primary categories have a distinct name and drawing', () => {
  const codes = [
    'ADOPTION', 'RND', 'DEMONSTRATION', 'COMMERCIALIZATION', 'CERTIFICATION', 'MARKET',
    'EXPORT', 'FINANCE', 'INVESTMENT', 'WORKFORCE', 'EDUCATION', 'ADVISORY', 'IP', 'STARTUP',
    'TRANSFER', 'SAFETY', 'SURVEY', 'SPACE', 'COST_RELIEF', 'QUALIFICATION', 'WORK_EXPERIENCE',
    'DATA', 'INTERNATIONAL', 'NETWORKING', 'COMPREHENSIVE',
  ]
  const rows = codes.map(code => render({ status: 'CLASSIFIED', code }))
  assert.equal(new Set(rows.map(row => row.match(/<strong[^>]*>([^<]+)<\/strong>/)[1])).size, 25)
  assert.equal(new Set(rows.map(row => row.match(/<svg.*<\/svg>/)[0])).size, 25)
})

test('legacy unknown, pending, and classified support labels remain distinct', () => {
  assert.ok(render({ status: 'NOT_APPLICABLE' }).includes('해당 없음'))
  assert.doesNotMatch(render({ status: 'NOT_APPLICABLE' }), /<svg/)
  assert.match(render({ status: 'NOT_APPLICABLE', noticeNature: { label: '일반 공고' } }), /<svg/)
  assert.ok(render(null).includes('확인 필요'))
  assert.ok(render(null, true).includes('분석 중'))
  assert.ok(render({ status: 'CLASSIFIED', code: 'DEMONSTRATION' }).includes('실증·시범'))
})
