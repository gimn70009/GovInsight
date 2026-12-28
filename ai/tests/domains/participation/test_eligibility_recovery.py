from app.domains.participation import completeness, focused
from app.domains.participation.schemas import Criterion, RewriteRequest, Source


def test_calendar_year_and_company_unit_preserve_thresholds():
    assert completeness.row_values_preserved("’25년 매출 기준", "2025년 매출 기준")
    assert completeness.row_values_preserved(
        "’25년 연 매출액 0원 초과 1억 400만원 미만",
        "2025년 연 매출액이 0원을 초과하고 1억400만 원 미만이어야 합니다.",
    )
    assert not completeness.row_values_preserved("1억 400만원 미만", "1억 400만원 이하")
    assert not completeness.row_values_preserved("1억 400만원 미만", "400만원 미만")
    assert not completeness.row_values_preserved("’25년 매출 기준", "2024년 매출 기준")
    assert not completeness.row_values_preserved("업력 25년 이상", "업력 2025년 이상")
    assert completeness.row_values_preserved("총 12개社 이상", "총 12개사 이상")
    assert not completeness.row_values_preserved("총 12개社 이상", "총 12개사 미만")
    assert not completeness.row_values_preserved("총 12개社 이상", "총 10개사 이상")


def test_role_and_recommendation_sections_are_not_dropped_before_inference():
    sections = [
        ("참여대상", "① 광역자치단체와 기초자치단체 공동 참여\n② 기초자치단체 단독 참여"),
        ("참가 대상", "ㅇ (대표 요건) 국내 소속 한국 국적자\nㅇ (팀 구성인원) 대표 포함 최대 5명"),
        ("신청(추천) 자격", "ㅇ (연구자) 기술협력에 기여한 연구수행자"),
        ("재포상 금지", "직전 표창일로부터 3년이 지나지 않은 자"),
    ]
    request = RewriteRequest(
        criteria=[Criterion(code=c, label=c, category="참여기업 조건") for c in focused.CODES],
        sources=[Source(id=str(i), group_label=title, excerpt=f"□ {title}\n{body}")
                 for i, (title, body) in enumerate(sections)],
    )
    selected = focused.select_sources(request)
    assert {s.id for s in selected} == {"0", "1", "2", "3"}
    for s in selected:
        assert sections[int(s.id)][1] in s.excerpt


def test_supplemental_ids_round_trip_without_colliding_with_existing_ids():
    sid = "u" + "a" * 64
    req = RewriteRequest(
        sources=[Source(id=sid, excerpt="□ 참여대상"), Source(id="u0", excerpt="기타")],
        criteria=[Criterion(code="IP", label="인증", category="조건")],
        program_context=[{"source_ids": [sid], "lines": ["사업명"]}],
    )
    selected, context, lookup = focused.model_sources(req.sources, req)
    alias = selected[0].id
    assert alias != "u0" and len(alias) < 10 and context[0].source_ids == [alias]
    draft = focused.Extraction(
        items=[dict(source_id=alias, text="지원합니다.", criterion="IP", kind="ELIGIBILITY",
                    quote="L1", details=[dict(source_id=alias, text="인증입니다.", quote="L1")])],
        unresolved_source_ids=[alias, "u0"],
    )
    result = focused.restore_ids(draft, lookup)
    assert result.items[0].source_id == result.items[0].details[0].source_id == sid
    assert result.unresolved_source_ids == [sid, "u0"]


def test_more_than_six_options_survive_validation():
    details = [{"source_id": "s", "quote": f"L{i + 2}", "text": f"제{i}유형도 신청할 수 있습니다."}
               for i in range(8)]
    item = focused.ExtractedCondition(
        source_id="s", criterion="BUSINESS_FORM", kind="ELIGIBILITY",
        text="다음 중 하나에 해당해야 합니다.", quote="L1", details=details,
    )
    assert len(item.details) == 8
