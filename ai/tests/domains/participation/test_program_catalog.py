import asyncio
import json

import pytest
from openai import pydantic_function_tool

from app.domains.participation import focused
from app.domains.participation.programs import Catalog, Program
from app.domains.participation.schemas import Criterion, ProgramContext, RewriteRequest, Source

LINES = [
    "2. 지원과제 유형",
    "□ (과제유형) 수행 주체별 특성을 고려하여 2개의 유형 중 선택하여 지원",
    "지원내용\t지원과제 유형\t지원과제 유형",
    "설치 지원\t일반\t기존 설비 교체",
    "설치 지원\tAI 기술 활용\t신규 구축",
    "3. 신청기간·방법 및 자격 등",
    "□ 신청자격",
]
QUOTE = "도입기업은 국내 제조기업이어야 합니다."


def program(name, ref="H1", parent=None):
    return Program(name=name, source_id=ref, parent_id=parent)


def request():
    return RewriteRequest(
        sources=[Source(id="s1", group_label="□ 신청자격", excerpt=QUOTE)],
        program_context=[ProgramContext(source_ids=["s1"], lines=LINES)],
        criteria=[Criterion(code=c, label=c, category="신청 자격") for c in focused.CODES],
    )


def answer(programs, scope):
    return focused.Extraction(programs=programs, items=[focused.ExtractedCondition(
        source_id="s1", criterion="BUSINESS_FORM", kind="ELIGIBILITY", text=QUOTE, quote="L1",
        audience="도입기업", scope=scope,
    )], unresolved_source_ids=[])


def test_one_call_sees_separate_type_table_before_eligibility_and_keeps_common_role():
    class Model:
        calls = 0

        def with_structured_output(self, schema, **options):
            contract = pydantic_function_tool(schema)["function"]["parameters"]
            assert "programs" in contract["required"] and options["strict"]
            return self

        async def ainvoke(self, messages, **kwargs):
            self.calls += 1
            payload = json.loads(messages[1].content)
            assert payload["outlines"]["H1"]["lines"] == LINES
            assert payload["outlines"]["H1"]["source_ids"] == ["s1"]
            return answer([program("일반"), program("AI 기술 활용")], "공통")

    model = Model()
    result = asyncio.run(focused.extract(request(), model))
    assert result.program_scopes_resolved and model.calls == 1
    item, = result.statements
    assert (item.scope, item.audience, item.text) == ("공통", "도입기업", QUOTE)


@pytest.mark.parametrize("entries,scope", [
    ([], "공통"),
    ([program("일반")], "P1"),
    ([program("도입기업", "s1"), program("기업", "s1")], "P1"),
    ([program("지원과제 유형"), program(LINES[1])], "공통"),
    ([program("일반"), program("다른사업")], "공통"),
    ([program("일반"), program("AI 기술 활용")], "P3"),
    ([program("일반"), program("AI 기술 활용")], "일반"),
    ([program("일반"), program("AI 기술 활용")], "P2"),
    ([program("일반"), program("AI 기술 활용", parent="P2")], "P2"),
])
def test_missing_or_ungrounded_labels_preserve_the_condition(entries, scope):
    req = request()
    result = focused.project(answer(entries, scope), req.sources, req)
    assert result.program_scopes_resolved
    item, = result.statements
    assert item.scope is None and item.audience == "도입기업" and item.text == QUOTE


def test_parallel_and_nested_programs_stay_with_their_own_citations():
    text = "성장사업\n일반 / 혁신형\n혁신형은 특허가 필요합니다."
    source = Source(id="a", excerpt=text)
    catalog = Catalog([program("성장사업", "a"), program("일반", "a", "P1"),
                       program("혁신형", "a", "P1")], {"a": source}, {})
    assert catalog.resolve("P2/P3", source, "일반 / 혁신형", {}, "L2") == (
        "성장사업 · 일반 / 성장사업 · 혁신형")
    assert catalog.resolve("P3", source, text.splitlines()[-1], {}, "L3") == "성장사업 · 혁신형"
    assert catalog.resolve("P2", source, "일반 / 혁신형", {}, "L2") is None
    assert catalog.resolve("P2", source, text.splitlines()[-1], {}, "L3") is None
    assert catalog.resolve("공통", source, text.splitlines()[-1], {}, "L3") is None


def test_table_column_and_document_ownership_prevent_cross_assignment():
    source = Source(id="a", excerpt="구분\tTrack 1\tTrack 10\n지원대상\t법인\t개인")
    other = Source(id="b", excerpt="Track 10")
    catalog = Catalog([program("Track 1", "a"), program("Track 10", "a")],
                      {"a": source, "b": other}, {"H1": {"source_ids": ["a"], "lines": []}})
    assert catalog.resolve("P2", source, "개인", {}, "L2:C3") == "Track 10"
    assert catalog.resolve("P1", source, "개인", {}, "L2:C3") is None
    assert catalog.resolve("P2", other, "Track 10", {}, "L1") is None


def test_integrated_notice_keeps_different_programs_in_separate_files():
    a, b = Source(id="a", excerpt="성장사업"), Source(id="b", excerpt="도약사업")
    contexts = {"H1": {"source_ids": ["a"], "lines": [a.excerpt]},
                "H2": {"source_ids": ["b"], "lines": [b.excerpt]}}
    catalog = Catalog([program("성장사업"), program("도약사업", "H2")],
                      {"a": a, "b": b}, contexts)
    assert catalog.resolve("P2", b, b.excerpt, {}, "L1") == "도약사업"
    assert catalog.resolve("P1", b, b.excerpt, {}, "L1") is None
    assert catalog.resolve("공통", a, QUOTE, {}, "L1") is None
