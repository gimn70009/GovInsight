import asyncio
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.domains.analysis.context.evaluation_settings import EvaluationSettingsSnapshot
from app.domains.analysis.proposals.writer import (
    ProposalWriter,
    TemplateInspectRequest,
    TemplateSection,
    company_evidence,
    draft_profile,
)
from app.domains.monitoring.parsers import proposal_ocr
from tests.domains.analysis.proposals.test_reliability import selection
from tests.domains.analysis.proposals.test_writer import request, settings, writing

MODULE = "app.domains.analysis.proposals.writer"


def configured():
    root = Path(__file__).resolve().parents[5]
    data = json.loads(
        (root / "backend/src/main/resources/opportunity-settings-defaults.json").read_text(
            encoding="utf-8"
        )
    )
    data["company"].update(
        name="실증기업", description="공장 데이터 분석", technologies=["센서", "MES"],
        projects=[
            {"title": "공장 시범 운영", "description": "온도 수집", "status": "COMPLETED"},
            {"title": "신규 연계", "description": "외부 센서", "status": "PLANNED"},
            {"title": "설비 검사", "description": "시험", "status": "IN_PROGRESS"},
        ],
        certifications=[{"name": "인증 A", "expiresOn": "2025-01-01", "status": "HELD"}],
    )
    data["criteria"]["tasks"] = ["희망 과업"]
    return EvaluationSettingsSnapshot.model_validate({"revision": 8, "data": data})


def test_short_company_facts_and_status_are_grounded_in_current_settings():
    snapshot = configured()
    profile = draft_profile(snapshot, "2026-12-15")
    facts = company_evidence(profile)
    assert "companyName: 실증기업" in facts
    assert "description: 공장 데이터 분석" in facts
    assert "technologies[0]: 센서" in facts
    assert sum(f.endswith(": 센서") for f in facts) == 1
    assert "희망 과업" not in str(profile)
    assert "계획 단계 과제" in str(facts) and "진행 중 과제" in str(facts)
    assert "인증 A: 만료" in str(facts)
    assert snapshot.data.company.certifications[0].status == "HELD"


def test_certificate_is_held_through_expiry_day_without_modifying_settings():
    snapshot = configured()
    expiry_day = draft_profile(snapshot, "2025-01-01")
    after_expiry = draft_profile(snapshot, "2025-01-02")
    assert "인증 A: 사용자 등록 보유 정보" in str(expiry_day["verifiedFacts"])
    assert "인증 A: 만료" in str(after_expiry["verifiedFacts"])
    assert snapshot.data.company.certifications[0].status == "HELD"


@pytest.mark.parametrize("established_on", [None, date(2020, 3, 10)])
@pytest.mark.parametrize("expires_on", [None, date(2025, 1, 1)])
def test_selected_fields_are_verified_batched_and_keep_source_order(established_on, expires_on):
    async def scenario():
        titles = [f"추진 과제 {i}" for i in range(1, 7)]
        fields = [TemplateSection(title=t, source_quote=t, selection_reason="추진 과제 설명입니다.")
                  for t in titles]
        company_settings = configured()
        company_settings.data.company.established_on = established_on
        company_settings.data.company.certifications[0].expires_on = expires_on
        data = request("\n".join(titles)).model_copy(update={
            "evaluation_settings": company_settings, "verified_sections": fields,
            "selected_titles": titles[:5][::-1],
        })
        model = SimpleNamespace(ainvoke=AsyncMock(side_effect=[
            writing(), {"sections": writing()["sections"][:1]},
        ]))
        writer = ProposalWriter()
        writer._template_outline = AsyncMock(side_effect=AssertionError("must use snapshot"))
        with (
            patch(MODULE + ".AnalysisSettings.from_env", return_value=settings()),
            patch(MODULE + ".ChatOpenAI", return_value=SimpleNamespace(
                with_structured_output=lambda schema: model
            )),
        ):
            result = await writer.write(data)
            assert [s.title for s in result.sections] == titles[:5]
            assert "공장 시범 운영" in result.sections[0].company_evidence[0]
            for call in model.ainvoke.call_args_list:
                payload = json.loads(call.args[0][1][1])
                assert payload["selected_outline"] == titles[:5]
                assert payload["company_profile"]["companyName"] == "실증기업"
                facts = str(payload["company_profile"]["verifiedFacts"])
                assert ("2020-03-10" in facts) is (established_on is not None)
                assert ("인증 A: 만료" in facts) is (expires_on is not None)
                assert "희망 과업" not in str(payload)
                evidence = payload["company_evidence"]
                assert not any("unknownFields" in item["fact"] for item in evidence)
            for invalid in [["없는 제목"], [titles[0], titles[0]]]:
                response = await writer.write(data.model_copy(update={"selected_titles": invalid}))
                assert response.status == "NEEDS_TEMPLATE"
            assert model.ainvoke.await_count == 2
    asyncio.run(scenario())


def test_retry_refreshes_a_cached_rejection_and_retains_ocr_grounding():
    async def scenario():
        writer = ProposalWriter()
        data = TemplateInspectRequest(file_name="공고.pdf", template_text="사업 안내")
        selector = SimpleNamespace(ainvoke=AsyncMock(side_effect=[
            selection(is_template=False), selection(1), selection(3)
        ]))
        with (
            patch(MODULE + ".AnalysisSettings.from_env", return_value=settings()),
            patch(MODULE + ".ChatOpenAI", return_value=SimpleNamespace(
                with_structured_output=lambda schema: selector
            )),
            patch(MODULE + ".supplement_for_form", new_callable=AsyncMock) as read,
        ):
            read.return_value = ""
            assert (await writer.inspect(data)).status == "NOT_WRITABLE"
            assert (await writer.inspect(data)).status == "NOT_WRITABLE"
            data = data.model_copy(update={"force_refresh": True})
            assert (await writer.inspect(data)).status == "WRITABLE"
            read.return_value = "실증 계획\n구체적으로 작성하세요."
            result = await writer.inspect(data)
            assert result.status == "WRITABLE"
            assert result.verified_sections[0].title == "실증 계획"
            assert result.verified_sections[0].source_quote in result.supplement
            assert selector.ainvoke.await_count == 3
    asyncio.run(scenario())


def test_form_ocr_prefers_narrative_pages_and_uses_only_matching_local_bytes(tmp_path):
    assert proposal_ocr.form_pages(["일반 공고", "실증 목표", "사업계획서"], [0]) == [1, 2, 0]

    async def scenario():
        path = tmp_path / "download"
        path.write_bytes(b"sample")
        data = TemplateInspectRequest(file_name="공고.pdf", template_text="원문",
                                      force_refresh=True, file_hash="a" * 64)
        with (
            patch.object(proposal_ocr, "_ORIGINALS", proposal_ocr.OrderedDict()),
            patch.object(proposal_ocr.VlmOcrSettings, "from_env",
                         return_value=proposal_ocr.VlmOcrSettings(api_key="test")),
            patch.object(proposal_ocr, "_read", return_value="추가 판독") as read,
        ):
            assert not await proposal_ocr.supplement_for_form(data, 100)
            read.assert_not_called()
            await proposal_ocr.remember_source(path, data.file_name, data.file_hash, 6)
            assert await proposal_ocr.supplement_for_form(data, 100) == "추가 판독"
            assert not await proposal_ocr.supplement_for_form(data, 4)
            read.side_effect = OSError()
            assert not await proposal_ocr.supplement_for_form(data, 100)
    asyncio.run(scenario())
