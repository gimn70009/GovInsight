"""Reconcile preparation checklists, strategy and plan with verified requirements."""

import json
import re
from datetime import datetime, timedelta, timezone

from app.domains.analysis.proposals.draft_models import ProposalDraftOutput
from app.domains.analysis.proposals.draft_sources import (
    _normalize_evidence,
    _submission_form_files,
    _verified_items,
)
from app.domains.analysis.proposals.eligibility_requirements import (
    _supplement_missing_eligibility_requirements,
)
from app.domains.analysis.proposals.eligibility_scope import application_source_text
from app.domains.analysis.proposals.submission_context import PREFERENCE_CONDITION
from app.domains.analysis.proposals.submission_requirements import reconcile_submission_documents
from app.domains.analysis.schemas.feasibility import ProfileCheck
from app.domains.analysis.schemas.proposal_plan import ProposalPlan
from app.domains.analysis.schemas.request import AnalysisDocumentRequest
from app.domains.analysis.schemas.result import (
    CompanyEvidenceLevel,
    DocumentAnalysisResult,
    EvidenceOrigin,
    PreparationChecklistItem,
    PreparationWorkType,
    ProposalPreparation,
    RequirementLevel,
    RequirementSource,
    RequirementStage,
    StrategyDecision,
    StrategyGap,
)
from app.domains.analysis.workflow.deadlines import resolve_application_deadline
from app.domains.analysis.workflow.profile_checks import (
    allowed_sizes,
    optional_participation,
    resolve_profile_check,
)


def _align_held_agenda(preparation: ProposalPreparation) -> None:
    if preparation.strategy.decision != StrategyDecision.HOLD:
        return
    items = []
    for text in preparation.meeting_agenda:
        original = text
        if re.search(r"(?:신청|참여)[을를]\s*전제로\s+(?!하|한|삼|두)", text):
            text = re.sub(
                r"(신청|참여)[을를]\s*전제로\s+(?!하|한|삼|두)",
                r"\1 요건을 충족한 경우에만 ", text,
            )
        elif (re.search(r"인력|예산|분담금|조달 한도|참여 여부", text)
              and re.search(r"(?:확정|결정|배정)합니다[.]?$", text)
              and not re.search(r"경우|면 |때|확인 후|조건|대안|중단|보류|가능|여력", text)):
            text = "선결조건을 충족하면 " + text
        if text == original or len(text) <= 100:
            items.append(text)
    preparation.meeting_agenda = list(dict.fromkeys(items))


def _verify_plan_criteria(plan: ProposalPlan | None, source_context: str) -> None:
    """Only attribute an evaluation criterion quoted from the provided notice excerpts."""
    if not plan or not plan.writing:
        return
    source = json.loads(source_context)
    excerpts = [source["noticeExcerpt"]]
    excerpts.extend(item["excerpt"] for item in source["attachmentExcerpts"])
    blocks = [
        re.sub(r"\s+", "", block)
        for excerpt in excerpts for block in excerpt.split("\n...\n")
    ]
    for point in plan.writing:
        if not point.evaluation_criterion:
            continue
        quote = re.sub(r"\s+", "", point.evaluation_criterion)
        if not any(quote in block for block in blocks):
            point.evaluation_criterion = None


def _retain_verified_source_references(
    draft: ProposalDraftOutput,
    document: AnalysisDocumentRequest,
    analysis: DocumentAnalysisResult | None = None,
) -> None:
    attachment_texts = {
        attachment.file_name: attachment.extracted_text or ""
        for attachment in document.attachments
    }
    eligibility_texts = {
        name: application_source_text(text) for name, text in attachment_texts.items()
    }
    draft.preparation.eligibility_checklist = _verified_items(
        [item for item in draft.preparation.eligibility_checklist
         if item.stage == RequirementStage.APPLICATION],
        application_source_text(document.content_text or ""),
        eligibility_texts,
    )
    verified_documents = _verified_items(
        draft.preparation.submission_documents,
        document.content_text or "",
        attachment_texts,
    )
    # Unverified citations must not establish a role or condition during table
    # reconciliation. Keep the candidate name so the final gate can flag it.
    draft.preparation.submission_documents = [
        item if item in verified_documents else item.model_copy(update={"source": None})
        for item in draft.preparation.submission_documents
    ]
    _supplement_missing_eligibility_requirements(draft, document)
    if analysis and analysis.comparison_summary:
        summary = analysis.comparison_summary
        schedule = summary.application_schedule
        deadline = (
            schedule.end if schedule
            else resolve_application_deadline(summary.application_deadline, "")
        )
        if deadline:
            draft.preparation.application_deadline = deadline.isoformat()
        elif schedule or analysis.opportunity.scoring_policy_version >= 11:
            draft.preparation.application_deadline = None
        for item in draft.preparation.eligibility_checklist:
            if item.source and optional_participation(
                summary.required_partner, [re.sub(r"\s+", "", item.source.excerpt)]
            ) and re.search(r"공동.*기관|컨소시엄|공동\s*참여", item.title):
                item.requirement_level = RequirementLevel.OPTIONAL
                item.detail = "공동기관 참여는 선택 사항으로 신청 자격을 제한하지 않습니다."
                item.next_action = "공동 참여를 선택할 경우에만 해당 기관의 요건을 검토합니다."
    _apply_registered_requirements(draft.preparation.eligibility_checklist, document)
    _supplement_missing_submission_files(draft, document)
    if not draft.preparation.submission_documents:
        draft.preparation.submission_documents = reconcile_submission_documents([], document)


def _apply_registered_requirements(
    items: list[PreparationChecklistItem], document: AnalysisDocumentRequest,
) -> None:
    """Resolve only standalone applicant clauses, never a partner or compound requirement."""
    settings = document.evaluation_settings
    if not settings or not settings.revision:
        return
    today = datetime.now(timezone(timedelta(hours=9))).date()
    for item in items:
        if not item.source or item.company_evidence_level == CompanyEvidenceLevel.OFFICIAL_DOCUMENT:
            continue
        clause = re.sub(r"\s+", "", item.source.excerpt).rstrip(".")
        clause = re.sub(r"^(?:신청기관|신청기업|국내기업|신청자)(?:은|는|이|가)", "", clause)
        if (re.search(r"공동|협력기관|참여기관", item.applies_to)
                and "신청기관" not in item.applies_to):
            continue
        cert = re.fullmatch(r"(.{2,45}?)(?:을|를)?보유(?:(?:해야|하여야)합니다)?", clause)
        age = re.fullmatch(
            r"((?:업력|설립|창업)(?:후)?만?\d{1,3}년이상)(?:경과)?(?:(?:해야|하여야)합니다)?",
            clause,
        )
        if cert:
            check = ProfileCheck(kind="CERT", requirement=cert[1], basis="TODAY")
        elif age:
            check = ProfileCheck(kind="AGE", requirement=age[1], basis="TODAY")
        elif allowed_sizes(clause):
            check = ProfileCheck(kind="TYPE", requirement=clause, basis="TODAY")
        else:
            continue
        finding = resolve_profile_check(settings.data.company, check, today)
        if finding.status == "CONFIRMED":
            item.company_evidence_level = CompanyEvidenceLevel.USER_CONFIRMED
            item.condition_score = 100
            item.detail = finding.detail
            item.next_action = "우리 회사 정보를 신청서에 반영합니다."


_SUBMISSION_DOCUMENT_TERMS = (
    "사업계획서",
    "확약서",
    "등기부등본",
    "사업자등록증",
    "재무제표",
    "감사보고서",
    "활용계획서",
    "견적서",
    "동의서",
    "참여확인서",
    "인감증명서",
    "납세증명서",
    "확인서",
    "증명서",
    "스캔본",
)
_QUALIFICATION_STATE_TERMS = (
    "자격",
    "여부",
    "충족",
    "보유",
    "승인",
    "허가",
    "개시",
    "제한",
    "중복",
)
_SCHEDULE_ONLY_TERMS = ("접수 마감", "제출 마감", "신청 기한", "접수 기간")


def _normalize_preparation_structure(draft: ProposalDraftOutput) -> None:
    preparation = draft.preparation
    eligibility: list[PreparationChecklistItem] = []
    documents = list(preparation.submission_documents)
    for item in preparation.eligibility_checklist:
        if _contains_any(item.title, _SCHEDULE_ONLY_TERMS):
            continue
        if _is_submission_document(item):
            documents.append(item)
        else:
            eligibility.append(item)

    # Legacy inputs remain readable, but are never emitted as a fourth list.
    for item in preparation.company_inputs:
        if _is_submission_document(item):
            documents.append(item)
        elif (
            item.source
            and item.source.origin in {EvidenceOrigin.NOTICE_BODY, EvidenceOrigin.ATTACHMENT}
            and item.requirement_level in {RequirementLevel.MANDATORY, RequirementLevel.CONDITIONAL}
        ):
            eligibility.append(item)
        else:
            source = item.source
            evidence = (
                f" 근거: {source.attachment_name or source.origin} "
                f"{source.section_title} {source.location or ''} {source.excerpt}"
                if source else ""
            )
            preparation.meeting_agenda.append(
                f"{item.title}: {item.detail} {item.next_action}{evidence}"
            )
    preparation.company_inputs = []
    preparation.eligibility_checklist = _deduplicate_items(eligibility)
    preparation.submission_documents = _deduplicate_items(documents)
    actions = {_normalize_evidence(item.next_action) for item in (*eligibility, *documents)}
    preparation.meeting_agenda = list(dict.fromkeys(
        agenda for agenda in preparation.meeting_agenda
        if _normalize_evidence(agenda) not in actions
    ))


def _build_preparation_highlights(preparation: ProposalPreparation) -> None:
    """Select existing list entries without another model call or new claims."""
    def rank(item: PreparationChecklistItem) -> tuple[int, int, int]:
        return (
            0 if item.stage == RequirementStage.APPLICATION else 1,
            {RequirementLevel.MANDATORY: 0, RequirementLevel.CONDITIONAL: 1,
             RequirementLevel.RECOMMENDED: 2, RequirementLevel.OPTIONAL: 3}[item.requirement_level],
            1 if item.company_evidence_level in {
                CompanyEvidenceLevel.OFFICIAL_DOCUMENT, CompanyEvidenceLevel.USER_CONFIRMED,
            } else 0,
        )
    documents = [item for item in preparation.submission_documents
                 if PREFERENCE_CONDITION not in item.applies_to
                 and not item.next_action.startswith(PREFERENCE_CONDITION)]
    pending = [
        item for item in preparation.eligibility_checklist
        if item.condition_score != 100 and item.requirement_level != RequirementLevel.OPTIONAL
    ]
    groups = [sorted(pending, key=rank), sorted(documents, key=rank)]
    selected = [group[0] for group in groups if group]
    gaps = [StrategyGap(gap=item.title, next_action=item.next_action,
                        owner="담당자 지정 필요", target_timing="신청 일정에 맞춰 확인합니다.",
                        work_type=item.work_type) for item in selected]
    if preparation.meeting_agenda:
        agenda = preparation.meeting_agenda[0]
        gaps.append(StrategyGap(gap=agenda[:300], next_action=agenda[:300],
                                owner="회의 참석자", target_timing="내부 회의에서 결정합니다.",
                                work_type=PreparationWorkType.INTERNAL_CONFIRMATION))
    remaining = [item for group in groups for item in group if item not in selected]
    for item in sorted(remaining, key=rank):
        if len(gaps) >= 4:
            break
        gaps.append(StrategyGap(gap=item.title, next_action=item.next_action,
                                owner="담당자 지정 필요",
                                target_timing="신청 일정에 맞춰 확인합니다.",
                                work_type=item.work_type))
    preparation.strategy.critical_gaps = gaps


def _is_submission_document(item: PreparationChecklistItem) -> bool:
    title = _normalize_evidence(item.title)
    has_document_term = any(
        _normalize_evidence(term) in title for term in _SUBMISSION_DOCUMENT_TERMS
    )
    describes_state = any(
        _normalize_evidence(term) in title for term in _QUALIFICATION_STATE_TERMS
    )
    return has_document_term and not describes_state


def _deduplicate_items(
    items: list[PreparationChecklistItem],
) -> list[PreparationChecklistItem]:
    deduplicated: list[PreparationChecklistItem] = []
    seen: set[tuple] = set()
    for item in items:
        identity = (_item_identity(item), item.stage, item.applies_to,
                    item.source.excerpt if item.source else "", item.detail, item.next_action)
        if identity in seen:
            continue
        deduplicated.append(item)
        seen.add(identity)
    return deduplicated


def _item_identity(item: PreparationChecklistItem) -> str:
    title = _normalize_evidence(item.title)
    document_terms = sorted(
        _normalize_evidence(term)
        for term in _SUBMISSION_DOCUMENT_TERMS
        if _normalize_evidence(term) in title
    )
    return "|".join(document_terms) if document_terms else title


def _contains_any(value: str, terms: tuple[str, ...]) -> bool:
    normalized = _normalize_evidence(value)
    return any(_normalize_evidence(term) in normalized for term in terms)


def _apply_strategy_eligibility_guardrails(draft: ProposalDraftOutput) -> None:
    approval_item = next(
        (
            item
            for item in draft.preparation.eligibility_checklist
            if _contains_any(item.title, ("규제특례", "실증특례", "임시허가"))
            and _contains_any(item.title, ("승인", "허가", "보유", "개시"))
        ),
        None,
    )
    if approval_item is None or approval_item.company_evidence_level in {
        CompanyEvidenceLevel.OFFICIAL_DOCUMENT,
        CompanyEvidenceLevel.USER_CONFIRMED,
    }:
        return

    strategy = draft.preparation.strategy
    strategy.decision = StrategyDecision.HOLD
    strategy.plan = None
    strategy.decision_reason = (
        "회사 명의의 규제특례 승인 제품 또는 서비스와 사업 개시 사실이 공식 증빙으로 "
        "확인되지 않아 현재는 지원 판단을 보류합니다."
    )
    strategy.recommended_project = (
        "규제특례 승인 제품 또는 서비스 확인 후 사업화 과제를 확정합니다."
    )
    strategy.recommended_participation = (
        "회사 명의의 규제특례 승인과 사업 개시 사실을 확인한 후 주관기관 신청 여부를 결정합니다."
    )
    strategy.alternative_participation = (
        "직접 신청 자격이 확인되지 않으면 이번 공고 신청은 보류하고 승인기업 대상 외주 수행은 "
        "별도의 영업 기회로 구분해 검토합니다."
    )


def _supplement_missing_submission_files(
    draft: ProposalDraftOutput,
    document: AnalysisDocumentRequest,
) -> None:
    documents = draft.preparation.submission_documents
    for inner_name, outer_name in _submission_form_files(document):
        normalized_name = _normalize_evidence(inner_name)
        stem = re.sub(r"\.(?:pdf|hwp|hwpx|docx?)$", "", inner_name, flags=re.IGNORECASE)
        normalized_stem = _normalize_evidence(stem)
        already_included = any(
            (
                item.source is not None
                and normalized_name
                == _normalize_evidence(item.source.attachment_name or "")
            )
            or normalized_stem in _normalize_evidence(item.title)
            for item in documents
        )
        if already_included or len(documents) >= 15:
            continue
        documents.append(
            PreparationChecklistItem(
                title=stem,
                detail=(
                    f"{outer_name} 안에서 {inner_name} 파일을 확인했지만 "
                    "실제 제출 대상과 적용 조건은 추가 확인이 필요합니다."
                ),
                next_action=(
                    "사업담당자가 공고의 제출서류 표와 파일 내용을 대조해 제출 여부를 확인합니다."
                ),
                requirement_level=RequirementLevel.CONDITIONAL,
                stage=RequirementStage.APPLICATION,
                applies_to="적용 대상 확인 필요",
                source=RequirementSource(
                    origin=EvidenceOrigin.ATTACHMENT,
                    attachment_name=inner_name,
                    section_title="ZIP 내부 제출서류 양식",
                    location=outer_name,
                    excerpt=f"[파일: {inner_name}]",
                ),
                company_evidence_level=CompanyEvidenceLevel.UNKNOWN,
            )
        )
