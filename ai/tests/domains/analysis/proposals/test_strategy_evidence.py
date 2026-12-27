import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.domains.analysis.context.company_profile import BISTELLIGENCE_PROFILE
from app.domains.analysis.proposals.drafting import (
    LangChainProposalGenerationRunner,
    _align_held_agenda,
    _compact_analysis_context,
    _parse_model_response,
)
from app.domains.analysis.proposals.plan_output import PlanModelOutput
from app.domains.analysis.proposals.strategy_evidence import strategy_evidence
from tests.domains.analysis.proposals.test_drafting import ProposalRunner, document, result

FUNDING = "민간부담금이 정부지원금보다 낮을 경우, 본 사업은 신청할 수 없음"
PURCHASE = "단순 범용·기성·양산되는 공정 장비‧설비 구입‧교체는 지원 대상에서 제외"
PARTNER = "공급기업은 유지보수까지 전 과정 수행이 필수입니다."


def evidence(text, filename="공고문.hwpx"):
    doc = document()
    doc.attachments[0].file_name = filename
    doc.attachments[0].extracted_text = text
    return strategy_evidence(doc, replace(
        BISTELLIGENCE_PROFILE, target_industries=("반도체", "조선"),
        technologies=("데이터 분석", "시스템 통합"),
    ))


def parse(source, *, agenda=(), **changes):
    payload = asyncio.run(ProposalRunner().generate(document(), result())).model_dump()
    preparation = payload["preparation"]
    preparation["meeting_agenda"] = list(agenda)
    preparation["strategy"].update(decision="HOLD", **changes)
    draft, _ = _parse_model_response(payload, {}, source)
    return draft.preparation


def rfp(name, partner="제한없음", mode="개별형"):
    return (
        f"과 제 명 {name}연구개발단계개발추진방식{mode}보안과제여부일반과제"
        f"주관연구개발기관유형제한없음필수참여 기관유형{partner}기술분류환경\n"
    )


def test_rank_and_compare_without_merging_institution_types():
    first = rfp("(총괄) 탄소비용 산정 (세부2) 통합플랫폼 개발", mode="통합형")
    second = rfp("반도체 배출량 산정 장비 개발", "기업")
    source = evidence(first + "데이터 분석 기술\n" + second * 2, "붙임1~6(양식).zip")
    assert len(source.projects) == 2
    assert source.projects[0].roles == ("제한없음", "기업")
    assert "데이터 분석 기술" in source.prompt()
    reason = "반도체 측정 장비보다 통합플랫폼의 분석 기능에 기존 시스템을 재사용합니다."
    proposal = parse(
        source, project_choice={"selected": 2, "alternative": 1, "reason": reason},
        recommended_project="탄소비용 통합플랫폼 검색 기능",
        recommended_participation="주관기관 유형과 수행역량이 확인되면 참여를 검토합니다.",
        plan={"actions": [{
            "title": "요건 검토", "detail": "주관기관 유형, 세부 기능과 제출 조건을 확인합니다.",
            "suggestedOwner": "기획", "material": "과제제안요구서",
        }]},
    )
    strategy = proposal.strategy
    assert reason in strategy.decision_reason
    assert "통합형" in strategy.recommended_participation
    assert "유형에 제한이 없습니다" in strategy.recommended_participation
    assert "수행역량이 확인되면" in strategy.recommended_participation
    assert strategy.plan.actions[0].detail == "세부 기능과 제출 조건을 확인합니다."
    assert "projectChoice" not in strategy.model_dump(by_alias=True)


@pytest.mark.parametrize("index", [1, 2, 99, "invalid"])
def test_unrelated_or_invalid_choice_cannot_add_another_tracks_facts(index):
    source = evidence(rfp("반도체 배출량 측정 장비") + rfp("기후변화 통합플랫폼"))
    strategy = parse(
        source, recommended_project="선박 운항 시뮬레이터",
        project_choice={"selected": index, "alternative": 2, "reason": "관련이 없습니다."},
    ).strategy
    assert "유형에 제한이 없습니다" not in strategy.recommended_participation


def stop(condition, quote=None, official=True):
    return dict(
        condition=condition, sourceQuote=quote,
        rationale="해당 공정의 실제 구축과 운영이 필요합니다.",
        type="OFFICIAL_REQUIREMENT" if official else "INTERNAL_RECOMMENDATION",
    )


def test_restore_exclusions_and_verify_quotes_before_saving():
    source = evidence(f"* {PURCHASE}\n** {FUNDING}\n{PARTNER}")
    strategy = parse(source, stop_criteria=[
        stop("단순 기성 설비의 구입만 있으면 중단합니다.", official=False),
        stop("공급기업이 유지보수까지 못하면 중단합니다.", PARTNER),
        stop("공급기업이 3개사 미만이면 중단합니다.", PARTNER),
        stop("투입 여력이 부족하면 참여하지 않습니다.", official=False),
    ]).strategy
    rows = strategy.stop_criteria
    assert len(rows) == 4
    assert sum(row.type == "OFFICIAL_REQUIREMENT" for row in rows) == 3
    assert any("민간부담금" in row.condition for row in rows)
    assert any("지원 대상에서 제외됩니다." in row.condition for row in rows)
    assert all("3개사" not in row.condition for row in rows)
    assert "sourceQuote" not in strategy.model_dump_json(by_alias=True)


def test_do_not_restore_a_scoped_exception_or_promote_unrelated_quotes():
    assert not evidence(PURCHASE + "\n다만, 실증용은 예외입니다.").exclusions
    assert not evidence(FUNDING, "기재 예시.hwpx").exclusions
    assert not evidence(rfp("반도체 장비 개발") + rfp("수자원 시설 관리") + FUNDING).exclusions
    strategy = parse(evidence(PARTNER), stop_criteria=[
        stop("임대계약이 없으면 사업을 중단합니다.", PARTNER),
        stop("기업 인증이 없으면 지원을 중단합니다.", "기업 인증 제출은 필수입니다."),
    ]).strategy
    assert all(row.type == "INTERNAL_RECOMMENDATION" for row in strategy.stop_criteria)
    assert "임대계약" not in strategy.stop_criteria[0].condition


def test_legacy_cut_and_long_decision_never_leave_a_fragment():
    comparison = "분석 시간과 누락 건수를 같은 자료로 비교합니다."
    plan = PlanModelOutput(outcome=comparison + " 그렇지 않으면 이 과제 검토를 중")
    assert plan.outcome == comparison
    longer = "기존 " * 40 + "공정 시간을 비교합니다."
    decision = "처리 시간이 단축되고 " * 8 + "비용이 줄면 확대합니다."
    plan = PlanModelOutput(outcome={"comparison": longer, "decision": decision})
    assert plan.outcome == longer
    plan = PlanModelOutput(outcome={"comparison": comparison, "decision": decision})
    assert plan.outcome == comparison + " " + decision


def test_keep_actual_meeting_decisions_and_remove_meta_review():
    choice = "실증처가 없으면 검토를 중단할지 결정합니다."
    cost = "현장 실증에 투입할 인원과 예산 한도를 정합니다."
    assert parse(evidence(PARTNER), agenda=[
        "정책자금 검토를 보류할지 결정합니다.", choice, cost,
    ]).meeting_agenda == [choice, cost]


def test_form_placeholders_never_become_track_options():
    fields = ["주관연구개발기관 대표자", "국문 영문", "전체 연구개발기간 2027. 1. 1."]
    assert not evidence("".join(rfp(name) for name in fields), "관련서식.zip").projects


def test_numeric_criteria_keep_basis_and_scope_in_one_model_input():
    base = result()
    basis = "과제 전체 사업비의 20% 이상은 자기부담금입니다."
    lead = "중소기업 3개사 이상 중 1개사를 주관기관으로 지정합니다."
    base.key_points = [basis, lead, "기술 상담은 2층에서 진행합니다."]
    context = json.loads(_compact_analysis_context(base))
    assert context["decisionCriteria"] == [basis, lead]


def test_hold_does_not_presume_application_or_commit_resources():
    prior = "참여를 전제로 하지 않고 자금 조달 대안을 결정합니다."
    agenda = [
        "주관기관 신청을 전제로 실증 대상을 결정합니다.",
        "연구개발 투입 인력을 확정합니다.", prior,
    ]
    preparation = parse(evidence(PARTNER), agenda=agenda)
    _align_held_agenda(preparation)
    _align_held_agenda(preparation)
    assert preparation.meeting_agenda == [
        "주관기관 신청 요건을 충족한 경우에만 실증 대상을 결정합니다.",
        "선결조건을 충족하면 연구개발 투입 인력을 확정합니다.", prior,
    ]
    preparation.strategy.decision = "GO"
    preparation.meeting_agenda = agenda.copy()
    _align_held_agenda(preparation)
    assert preparation.meeting_agenda == agenda


@pytest.mark.parametrize("advisory", [True, False])
def test_one_call_for_both_generation_modes(advisory):
    doc = document()
    doc.content_text += f"\n* {PURCHASE}\n** {FUNDING}"
    base = result()
    if advisory:
        base.eligibility = "INELIGIBLE"
    draft = asyncio.run(ProposalRunner().generate(doc, base)).model_dump()
    payload = draft["preparation"] if advisory else draft
    runner = LangChainProposalGenerationRunner.__new__(LangChainProposalGenerationRunner)
    runner._settings = SimpleNamespace(max_text_chars=20_000, proposal_timeout_seconds=5)
    model = AsyncMock()
    model.ainvoke.return_value = {"parsed": payload}
    if advisory:
        runner._advisory_model = model
    else:
        runner._draft_model = model
    saved = asyncio.run(runner.generate(doc, base)).preparation
    model.ainvoke.assert_awaited_once()
    assert "공고 명시 제외 조건" in model.ainvoke.call_args.args[0]
    assert any("민간부담금" in row.condition for row in saved.strategy.stop_criteria)
