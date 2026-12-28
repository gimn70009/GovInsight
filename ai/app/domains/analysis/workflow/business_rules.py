"""Validate analysis results and recover usable sections from incomplete narratives."""

import re
from dataclasses import replace
from datetime import date
from typing import Literal

from app.domains.analysis.schemas.request import AnalysisDocumentRequest
from app.domains.analysis.schemas.result import (
    AnalysisDraft,
    DocumentImportance,
    Eligibility,
    Favorability,
    OpportunityDimensionType,
    ProposalDocumentType,
    ProposalDraftStatus,
    ProposalSection,
)
from app.domains.analysis.workflow.agent import AgentAnalysis
from app.domains.analysis.workflow.expired_notice import (
    _add_expired_notice_context,
    _application_expired,
    _expired_narrative_findings,
    _expired_narrative_violations,
)
from app.domains.analysis.workflow.urgency import _normalize_urgency_score

AnalysisPath = Literal["new", "updated", "unchanged"]

_COMPANY_REFERENCE = re.compile(
    r"(?<!\w)(?:현재[ \t]+)?(?:(?:우리[ \t]*)?회사(?:의)?[ \t]*(?:등록[ \t]*)?"
    r"(?:정보|프로필(으로|은|을|과|이(?=\s|$|[.,]))?)|사용자[ \t]*등록[ \t]*정보)"
)
_REGISTRATION_REFERENCE = re.compile(
    r"(?:^|(?<=[.!?]\s))(?:현재[ \t]+)?등록 정보(?=에는|에서|만으로)", re.M
)
_COMPANY_PARTICLES = {"으로": "로", "은": "는", "을": "를", "과": "와", "이": "가"}


def _company_wording(text: str, maximum: int, *, minimum: int = 10) -> str:
    value = _COMPANY_REFERENCE.sub(
        lambda match: "우리 회사 정보" + _COMPANY_PARTICLES.get(match[1], ""), text
    )
    value = _REGISTRATION_REFERENCE.sub("우리 회사 정보", value)
    value = re.sub(
        r"우리 회사 정보에는 ([^.!?。,\n]{1,80}[이가]) 없어 우리 회사 정보에서 확인되지 않습니다",
        r"우리 회사 정보에서 \1 확인되지 않습니다", value,
    )
    # Never truncate a completed sentence or trigger a paid retry just to change a label.
    return value if minimum <= len(value) <= maximum else text


def _business_rule_violations(
    path: AnalysisPath,
    required_tools: list[str],
    candidate: AgentAnalysis,
    analysis_date: date | None = None,
) -> list[str]:
    _normalize_urgency_score(candidate, analysis_date)
    _normalize_internal_field_names(candidate)
    _normalize_opportunity_reason_style(candidate)
    if _application_expired(candidate):
        candidate.draft.eligibility = Eligibility.INELIGIBLE
    _normalize_proposal_recommendation(candidate)
    violations = [
        f"필수 근거 도구 {tool_name}을 사용하지 않았습니다."
        for tool_name in required_tools
        if tool_name not in candidate.used_tools
    ]
    dimension_scores = {
        dimension.type: dimension.score
        for dimension in candidate.draft.opportunity.dimensions
    }
    company_fit_score = dimension_scores.get(OpportunityDimensionType.COMPANY_FIT, 0)
    _normalize_deterministic_business_fields(path, company_fit_score, candidate)
    _add_expired_notice_context(candidate)
    violations.extend(_expired_narrative_violations(candidate, analysis_date))
    for section in candidate.draft.proposal.sections:
        violations.extend(_section_narrative_violations(section))
    return violations


def _section_narrative_violations(section: ProposalSection) -> list[str]:
    violations = []
    paragraphs = re.split(r"(?:\r?\n[ \t]*){2,}", section.body.strip())
    if any(not re.search(r"[.!?。][\"'’”)]*$", p.rstrip()) for p in paragraphs):
        violations.append(
            f"공고 포인트 '{section.title}'에 미완성이거나 종결 부호가 없는 문단이 있습니다. "
            "근거를 유지하여 1000자 이내의 완결된 합니다체 문장으로 다시 작성하세요. "
            "끝에 마침표만 붙이지 말고 미완성 내용을 확인해 문장 전체를 완성하세요."
        )
    if re.search(
        r"(?:^|[.!?]\s+|\n)\s*(?:핵심 판단|근거|공고 근거|(?:우리 )?회사 정보와의 관계|"
        r"적용 범위의 한계|평가 우선순위와 준비사항|마감·제출 요건|미확인 조건|"
        r"산업적 연관성|기술적 연관성|완료 실적|진행 중인 과제|경쟁력과 한계)\s*[:：]",
        section.body,
    ):
        violations.append(
            f"공고 포인트 '{section.title}'의 라벨형 소제목을 제거하고 "
            "근거와 의미를 자연스러운 합니다체 문단으로 연결해 다시 작성하세요."
        )
    return violations


_OMITTED_NARRATIVE_NOTE = (
    "이 항목의 상세 설명은 자동 작성 결과를 확인하지 못해 생략했습니다. "
    "세부 조건은 공고 원문을 확인해 주세요."
)
_CLOSED_NARRATIVE_NOTE = (
    "접수가 종료된 공고로 현재 신규 신청은 불가능합니다. "
    "이 항목의 상세 설명은 시점 확인이 필요해 생략했습니다. "
    "세부 조건은 공고 원문을 확인해 주세요."
)


def _build_narrative_fallback(
    path: AnalysisPath,
    required_tools: list[str],
    candidate: AgentAnalysis,
    analysis_date: date,
) -> tuple[AgentAnalysis | None, list[str]]:
    """Omit only failed narrative fields, then revalidate evidence, policy and schema."""
    if any(tool not in candidate.used_tools for tool in required_tools):
        return None, []
    fallback = replace(
        candidate,
        draft=candidate.draft.model_copy(deep=True),
        used_tools=list(candidate.used_tools),
    )
    expired_fields = {
        field for field, _ in _expired_narrative_findings(fallback, analysis_date)
    }
    omitted_fields = []
    draft = fallback.draft
    if "summary" in expired_fields:
        draft.summary = _CLOSED_NARRATIVE_NOTE
        omitted_fields.append("summary")
    invalid_points = {
        index for index in range(len(draft.key_points))
        if f"key_points[{index}]" in expired_fields
    }
    if invalid_points:
        draft.key_points = [
            point for index, point in enumerate(draft.key_points)
            if index not in invalid_points
        ] + [_CLOSED_NARRATIVE_NOTE]
        omitted_fields.extend(f"key_points[{index}]" for index in sorted(invalid_points))
    for index, section in enumerate(draft.proposal.sections):
        field = f"proposal.sections[{index}].body"
        if field in expired_fields:
            section.body = _CLOSED_NARRATIVE_NOTE
            omitted_fields.append(field)
        elif _section_narrative_violations(section):
            section.body = _OMITTED_NARRATIVE_NOTE
            omitted_fields.append(field)
    # If the required closed notice could not fit in a 1000-character section,
    # retain the other fields and replace only the second insight with an explicit note.
    if _application_expired(fallback) and not any(
        re.search(r"접수[^.]{0,25}(?:종료|지났|불가)", section.body)
        for section in draft.proposal.sections
    ):
        draft.proposal.sections[1].body = _CLOSED_NARRATIVE_NOTE
        field = "proposal.sections[1].body"
        if field not in omitted_fields:
            omitted_fields.append(field)
    if not omitted_fields:
        return None, []
    if _business_rule_violations(path, required_tools, fallback, analysis_date):
        return None, []
    try:
        validated = AnalysisDraft.model_validate(draft.model_dump())
    except ValueError:
        return None, []
    return replace(fallback, draft=validated), omitted_fields


def _normalize_deterministic_business_fields(
    path: AnalysisPath,
    company_fit_score: int,
    candidate: AgentAnalysis,
) -> None:
    if path == "new":
        candidate.draft.favorable_or_not = Favorability.NOT_APPLICABLE
    elif path == "updated" and candidate.draft.favorable_or_not == Favorability.NOT_APPLICABLE:
        candidate.draft.favorable_or_not = Favorability.REVIEW_REQUIRED
    elif path == "unchanged":
        candidate.draft.favorable_or_not = Favorability.NEUTRAL

    if (
        candidate.draft.importance == DocumentImportance.HIGH
        and company_fit_score < 50
    ):
        candidate.draft.importance = DocumentImportance.NORMAL

    # Match by meaning-bearing title; never relabel an old strategy as a notice insight.
    expected_titles = ["우리 회사와 연결되는 부분", "이 공고에서 중요하게 볼 점"]
    by_title = {section.title: section for section in candidate.draft.proposal.sections}
    fallback_bodies = [
        "회사와 공고의 연결점에 대한 분석이 충분히 생성되지 않았습니다.",
        "공고의 주요 특징에 대한 분석이 충분히 생성되지 않았습니다.",
    ]
    sections = [
        by_title.get(title) or ProposalSection(title=title, body=body)
        for title, body in zip(expected_titles, fallback_bodies, strict=True)
    ]
    candidate.draft.proposal.sections = sections


def _normalize_proposal_recommendation(candidate: AgentAnalysis) -> None:
    """Apply the deterministic 60-point proposal threshold before validation."""
    proposal = candidate.draft.proposal
    if proposal.document_type != ProposalDocumentType.PROPOSAL_REQUEST:
        return
    company_fit = next(
        (
            dimension.score
            for dimension in candidate.draft.opportunity.dimensions
            if dimension.type == OpportunityDimensionType.COMPANY_FIT
        ),
        0,
    )
    if company_fit >= 60 and candidate.draft.eligibility != Eligibility.INELIGIBLE:
        if proposal.draft_status == ProposalDraftStatus.NOT_RECOMMENDED:
            proposal.draft_status = ProposalDraftStatus.REVIEW_REQUIRED
            proposal.draft_reason = (
                "신청 요건과 제출 양식을 확인한 뒤 제안서 작성을 검토할 수 있습니다."
            )
        return
    proposal.draft_status = ProposalDraftStatus.NOT_RECOMMENDED
    proposal.draft_reason = (
        "신청 접수기한이 지나 신규 접수가 불가능하므로 제안서 작성을 권장하지 않습니다."
        if _application_expired(candidate) else
        "필수 신청 요건을 충족하지 않아 제안서 작성을 권장하지 않습니다."
        if candidate.draft.eligibility == Eligibility.INELIGIBLE else
        "회사 적합도가 제안 생성 기준인 60점에 미달하여 제안 생성을 권장하지 않습니다."
    )
    proposal.source_attachment_names = []
    proposal.template_sections = []
    proposal.draft_sections = []
    proposal.preparation = None


_PROPOSAL_TEMPLATE_PATTERN = re.compile(
    r"(?:신청\s*서식|제출\s*(?:서류\s*)?서식|사업\s*계획서|연구개발\s*계획서|제안서\s*양식)",
    re.IGNORECASE,
)


def _normalize_proposal_document_type(
    document: AnalysisDocumentRequest,
    candidate: AgentAnalysis,
) -> None:
    """Treat an explicitly attached application template as deterministic evidence."""
    evidence_names = [
        attachment.file_name
        for attachment in document.attachments
        if attachment.extracted_text and attachment.extracted_text.strip()
    ]
    has_template = any(_PROPOSAL_TEMPLATE_PATTERN.search(name) for name in evidence_names)
    if not has_template:
        return
    proposal = candidate.draft.proposal
    if proposal.document_type == ProposalDocumentType.PROPOSAL_REQUEST:
        return
    proposal.document_type = ProposalDocumentType.PROPOSAL_REQUEST
    proposal.draft_status = ProposalDraftStatus.REVIEW_REQUIRED
    proposal.draft_reason = (
        "내용 분석이 완료된 신청서식 또는 사업계획서 양식이 확인되어 "
        "사업 제안 검토 대상 공고로 분류했습니다."
    )
    proposal.source_attachment_names = []
    proposal.template_sections = []
    proposal.draft_sections = []
    proposal.preparation = None


def _normalize_opportunity_reason_style(candidate: AgentAnalysis) -> None:
    replacements = {
        "->": "에서",
        "→": "에서",
        "적용한 항목별 점수": "평가 근거",
    }
    for dimension in candidate.draft.opportunity.dimensions:
        reason = dimension.reason
        for source, target in replacements.items():
            reason = reason.replace(source, target)
        reason = re.sub(r"총\s*\d{1,3}\s*점", "종합 평가", reason)
        reason = re.sub(r"\s+", " ", reason).strip()
        if len(reason) < 10:
            reason = "원문에서 구체적인 판단 근거를 확인하지 못했습니다."
        dimension.reason = reason


def _normalize_internal_field_names(candidate: AgentAnalysis) -> None:
    replacements = {
        "targetIndustries": "회사의 대상 산업",
        "services": "제공 서비스",
        "technologies": "보유 기술",
        "relevantProjectTypes": "관련 수행 분야",
        "caseStudies": "수행 사례",
        "verifiedFacts": "확인된 우리 회사 정보",
        "unknownFields": "추가 확인이 필요한 우리 회사 정보",
        "evidenceLimitations": "우리 회사 정보의 한계",
        "sourceUrls": "정보 출처",
        "analysisDate": "분석일",
    }
    for dimension in candidate.draft.opportunity.dimensions:
        for internal_name, display_name in replacements.items():
            dimension.reason = dimension.reason.replace(internal_name, display_name)
