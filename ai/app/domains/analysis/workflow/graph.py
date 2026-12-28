import json
import logging
import re
import time
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.domains.analysis.schemas.request import (
    AnalysisChangeType,
    AnalysisDocumentRequest,
)
from app.domains.analysis.schemas.result import (
    AnalysisDraft,
    DocumentAnalysisResult,
    DocumentImportance,
    Eligibility,
    Favorability,
    OpportunityDimensionType,
    ProposalDocumentType,
    ProposalDraftStatus,
    ProposalSection,
)
from app.domains.analysis.workflow.agent import AgentAnalysis, AnalysisRunner
from app.domains.analysis.workflow.application_schedule import resolve_schedule
from app.domains.analysis.workflow.configured_scoring import finalize_configured_score
from app.domains.analysis.workflow.deadlines import (
    has_calendar_date,
    normalize_deadline_presentation,
    resolve_application_deadline,
    single_event_date,
)
from app.domains.analysis.workflow.notice_insights import remove_repetitions
from app.domains.analysis.workflow.notice_scope import current_sources
from app.domains.analysis.workflow.profile_checks import apply_profile_checks
from app.domains.analysis.workflow.retry_policy import TIMEOUT_FEEDBACK, is_timeout_error
from app.domains.analysis.workflow.schedule_narrative import reconcile_schedule
from app.domains.analysis.workflow.score_inputs import score_preparation


class AnalysisWorkflowError(RuntimeError):
    pass


logger = logging.getLogger(__name__)


AnalysisPath = Literal["new", "updated", "unchanged"]


class AnalysisGraphState(TypedDict, total=False):
    document: AnalysisDocumentRequest
    path: AnalysisPath
    required_tools: list[str]
    attempt: int
    feedback: str
    candidate: AgentAnalysis | None
    retained_candidate: AgentAnalysis | None
    omitted_fields: list[str]
    result: DocumentAnalysisResult | None
    error: str


class DocumentAnalysisWorkflow:
    def __init__(
        self,
        runner: AnalysisRunner,
        max_attempts: int,
        analysis_date: date | None = None,
    ) -> None:
        self._runner = runner
        self._max_attempts = max_attempts
        self._analysis_date = analysis_date or datetime.now(
            timezone(timedelta(hours=9))
        ).date()
        self._graph = self._build_graph()

    async def analyze(self, document: AnalysisDocumentRequest) -> DocumentAnalysisResult:
        state = await self._graph.ainvoke({"document": document, "attempt": 0})
        result = state.get("result")
        retained = state.get("retained_candidate")
        if result is None and retained is not None:
            # A fully validated partial result survives exhausted wording repairs,
            # including a later model timeout. It is local to this document's graph state.
            result = self._finalize_node({**state, "candidate": retained}).get("result")
            logger.warning(
                "일부 설명 생략 후 분석 보존. detection_id=%s version_id=%s "
                "attempt=%s omitted_fields=%s",
                document.detection_id,
                document.version_id,
                state["attempt"],
                ",".join(state.get("omitted_fields", [])),
            )
        if result is None:
            raise AnalysisWorkflowError(state.get("error", "문서 분석에 실패했습니다."))
        return result

    def _build_graph(self):
        builder = StateGraph(AnalysisGraphState)
        builder.add_node("prepare_context", self._prepare_context_node)
        builder.add_node("analyze_new", self._analyze_new_node)
        builder.add_node("analyze_updated", self._analyze_updated_node)
        builder.add_node("analyze_unchanged", self._analyze_unchanged_node)
        builder.add_node("validate_business_rules", self._validate_business_rules_node)
        builder.add_node("finalize", self._finalize_node)

        builder.add_edge(START, "prepare_context")
        builder.add_conditional_edges(
            "prepare_context",
            self._route_analysis_path,
            {
                "new": "analyze_new",
                "updated": "analyze_updated",
                "unchanged": "analyze_unchanged",
            },
        )
        for node_name in ("analyze_new", "analyze_updated", "analyze_unchanged"):
            builder.add_conditional_edges(
                node_name,
                self._route_after_analyze,
                {
                    "validate": "validate_business_rules",
                    "retry_new": "analyze_new",
                    "retry_updated": "analyze_updated",
                    "retry_unchanged": "analyze_unchanged",
                    "failed": END,
                },
            )
        builder.add_conditional_edges(
            "validate_business_rules",
            self._route_after_validate,
            {
                "completed": "finalize",
                "retry_new": "analyze_new",
                "retry_updated": "analyze_updated",
                "retry_unchanged": "analyze_unchanged",
                "failed": END,
            },
        )
        builder.add_edge("finalize", END)
        return builder.compile()

    def _prepare_context_node(self, state: AnalysisGraphState) -> AnalysisGraphState:
        document = state["document"]
        path = _analysis_path(document.change_type)
        required_tools = ["get_document_content", "get_company_profile"]
        if any(
            attachment.extracted_text and attachment.extracted_text.strip()
            for attachment in document.attachments
        ):
            required_tools.append("get_attachment_texts")
        if path == "updated" and document.previous_version is not None:
            required_tools.append("compare_previous_version")
        if path == "updated" and document.previous_analysis is not None:
            required_tools.append("get_previous_analysis")
        return {
            "path": path,
            "required_tools": required_tools,
            "feedback": "",
            "candidate": None,
            "retained_candidate": None,
            "omitted_fields": [],
            "result": None,
            "error": "",
        }

    async def _analyze_new_node(self, state: AnalysisGraphState) -> AnalysisGraphState:
        return await self._analyze_node(state)

    async def _analyze_updated_node(self, state: AnalysisGraphState) -> AnalysisGraphState:
        return await self._analyze_node(state)

    async def _analyze_unchanged_node(self, state: AnalysisGraphState) -> AnalysisGraphState:
        return await self._analyze_node(state)

    async def _analyze_node(self, state: AnalysisGraphState) -> AnalysisGraphState:
        attempt = state.get("attempt", 0) + 1
        document = state["document"]
        started_at = time.perf_counter()
        logger.info(
            "공고 분석 시도 시작. detection_id=%s version_id=%s attempt=%s max_attempts=%s",
            document.detection_id,
            document.version_id,
            attempt,
            self._max_attempts,
        )
        try:
            candidate = await self._runner.analyze(
                document,
                feedback=state.get("feedback") or None,
            )
            logger.info(
                "공고 분석 시도 완료. detection_id=%s version_id=%s "
                "attempt=%s elapsed_seconds=%.2f",
                document.detection_id,
                document.version_id,
                attempt,
                time.perf_counter() - started_at,
            )
            return {
                "attempt": attempt,
                "candidate": candidate,
                "result": None,
                "error": "",
            }
        except Exception as exception:
            error = _safe_error(exception)
            logger.warning(
                "공고 분석 시도 실패. detection_id=%s version_id=%s "
                "attempt=%s elapsed_seconds=%.2f error=%s",
                document.detection_id,
                document.version_id,
                attempt,
                time.perf_counter() - started_at,
                error,
            )
            return {
                "attempt": attempt,
                "candidate": None,
                "result": None,
                "feedback": f"이전 분석 시도가 실패했습니다: {error}",
                "error": error,
            }

    def _validate_business_rules_node(self, state: AnalysisGraphState) -> AnalysisGraphState:
        candidate = state.get("candidate")
        if candidate is None:
            return {"error": "검증할 분석 결과가 없습니다."}

        _normalize_proposal_document_type(state["document"], candidate)
        urgency = next(d for d in candidate.draft.opportunity.dimensions
                       if d.type == OpportunityDimensionType.URGENCY)
        schedule = resolve_schedule(
            state["document"], candidate.draft.comparison_summary.application_deadline,
            urgency.reason, self._analysis_date,
        )
        candidate = replace(candidate, schedule=schedule)
        reconcile_schedule(candidate.draft, candidate.feasibility, schedule)
        if candidate.feasibility is not None:
            apply_profile_checks(
                state["document"], candidate.draft, candidate.feasibility, self._analysis_date,
                schedule=schedule,
            )
        violations = _business_rule_violations(
            state["path"],
            state["required_tools"],
            candidate,
            self._analysis_date,
        )
        if violations:
            retained, omitted_fields = _build_narrative_fallback(
                state["path"], state["required_tools"], candidate, self._analysis_date,
            )
            retained_update: AnalysisGraphState = {}
            if retained is not None:
                retained_update = {
                    "retained_candidate": retained,
                    "omitted_fields": omitted_fields,
                }
            error = "다음 검증 문제를 모두 수정해서 다시 분석하세요: " + "; ".join(violations)
            feedback = error
            narrative_feedback = _expired_narrative_feedback(candidate, self._analysis_date)
            if narrative_feedback:
                feedback += "\n" + narrative_feedback
            logger.warning(
                "공고 분석 업무 검증 실패. detection_id=%s version_id=%s "
                "attempt=%s violation_count=%s retry_remaining=%s error=%s",
                state["document"].detection_id,
                state["document"].version_id,
                state["attempt"],
                len(violations),
                max(0, self._max_attempts - state["attempt"]),
                error,
            )
            return {
                "candidate": None,
                "feedback": feedback,
                # Feedback excerpts go only to the model, never to failure logs or callbacks.
                "error": error,
                **retained_update,
            }
        try:
            draft = AnalysisDraft.model_validate(candidate.draft.model_dump())
        except ValueError as exception:
            feedback = (
                "분석 결과가 정책 검증을 통과하지 못했습니다. "
                "제안 상태와 회사 적합성 및 신청 자격을 일치시키세요."
            )
            logger.warning(
                "공고 분석 정책 검증 실패. detection_id=%s version_id=%s attempt=%s error=%s",
                state["document"].detection_id,
                state["document"].version_id,
                state["attempt"],
                exception,
            )
            return {
                "candidate": None,
                "feedback": feedback,
                "error": feedback,
            }
        return {
            "candidate": replace(candidate, draft=draft),
            "feedback": "",
            "error": "",
        }

    def _finalize_node(self, state: AnalysisGraphState) -> AnalysisGraphState:
        document = state["document"]
        candidate = state["candidate"]
        if candidate is None:
            return {"error": "최종 분석 결과가 없습니다."}
        draft = candidate.draft
        evidence = candidate.feasibility
        schedule = candidate.schedule
        saved = draft.opportunity.scoring_evidence
        notice = saved.notice if saved else None
        if document.evaluation_settings:
            # Apply score-only rules after all eligibility and proposal validations.
            if notice and evidence and candidate.score_preparation:
                evidence = score_preparation(
                    evidence, candidate.score_preparation, notice, current_sources(document)
                )
            if schedule and (not schedule.end or (notice and notice.dates)):
                schedule = resolve_schedule(
                    document, draft.comparison_summary.application_deadline, "",
                    self._analysis_date, scoring=True, notice=notice,
                )
                if schedule.end or draft.comparison_summary.application_schedule:
                    draft.comparison_summary.application_schedule = schedule
        opportunity = finalize_configured_score(
            draft.opportunity, document.evaluation_settings,
            draft.comparison_summary.application_deadline, self._analysis_date,
            evidence=evidence, eligibility=draft.eligibility, schedule=schedule,
        )
        # Only generated explanations use the settings label. Keep evidence and form names intact.
        for dimension in opportunity.dimensions:
            dimension.reason = _company_wording(dimension.reason, 500)
        for section in draft.proposal.sections:
            section.body = _company_wording(section.body, 1000)
        remove_repetitions([
            section for section in draft.proposal.sections
            if section.body not in {_CLOSED_NARRATIVE_NOTE, _OMITTED_NARRATIVE_NOTE}
        ])
        draft.proposal.draft_reason = _company_wording(draft.proposal.draft_reason, 1000)
        result = DocumentAnalysisResult(
            detection_id=document.detection_id,
            document_id=document.document_id,
            version_id=document.version_id,
            summary=_company_wording(draft.summary, 4000, minimum=20),
            key_points=[_company_wording(point, 1000, minimum=1) for point in draft.key_points],
            importance=draft.importance,
            reason=_company_wording(draft.reason, 1000),
            eligibility=draft.eligibility,
            favorable_or_not=draft.favorable_or_not,
            proposal=draft.proposal,
            opportunity=opportunity,
            used_tools=candidate.used_tools,
            model_name=candidate.model_name,
            comparison_summary=draft.comparison_summary,
        )
        return {"result": result, "error": ""}

    def _route_analysis_path(self, state: AnalysisGraphState) -> AnalysisPath:
        return state["path"]

    def _route_after_analyze(
        self, state: AnalysisGraphState
    ) -> Literal["validate", "retry_new", "retry_updated", "retry_unchanged", "failed"]:
        if state.get("candidate") is not None and not state.get("error"):
            return "validate"
        return self._retry_route(state)

    def _route_after_validate(
        self, state: AnalysisGraphState
    ) -> Literal["completed", "retry_new", "retry_updated", "retry_unchanged", "failed"]:
        if state.get("candidate") is not None and not state.get("error"):
            return "completed"
        return self._retry_route(state)

    def _retry_route(
        self, state: AnalysisGraphState
    ) -> Literal["retry_new", "retry_updated", "retry_unchanged", "failed"]:
        if state["attempt"] >= self._max_attempts:
            return "failed"
        return {
            "new": "retry_new",
            "updated": "retry_updated",
            "unchanged": "retry_unchanged",
        }[state["path"]]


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


def _analysis_path(change_type: AnalysisChangeType) -> AnalysisPath:
    return {
        AnalysisChangeType.NEW_DOCUMENT: "new",
        AnalysisChangeType.UPDATED_DOCUMENT: "updated",
        AnalysisChangeType.UNCHANGED_DOCUMENT: "unchanged",
    }[change_type]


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


def _application_expired(candidate: AgentAnalysis) -> bool:
    if candidate.schedule:
        return candidate.schedule.status == "CLOSED"
    return any(
        item.type == OpportunityDimensionType.URGENCY and "마감 지남" in item.reason
        for item in candidate.draft.opportunity.dimensions
    )


def _add_expired_notice_context(candidate: AgentAnalysis) -> None:
    if not _application_expired(candidate):
        return
    note = "접수가 종료된 공고로 현재 신규 신청은 불가능합니다."
    for section in candidate.draft.proposal.sections:
        if section.title != "이 공고에서 중요하게 볼 점":
            continue
        if re.search(r"접수[^.]{0,25}(?:종료|지났|불가)", section.body):
            return
        if len(note) + len(section.body) + 2 <= 1000:
            section.body = note + "\n\n" + section.body
        # Oversized output is handled by the existing bounded repair path below.


# Match current action predicates, not an arbitrary "해야 합니다" after a notice keyword.
# In particular, "필요했습니다", "중요했던" and reviewing eligibility are not applications.
_CURRENT_ACTION = re.compile(
    r"(?:신청|접수|제출)(?:[을를이가은는]?\s*)"
    r"(?:해야\s*합니다|하세요|하시기\s*바랍니다|"
    r"할\s*(?:수\s*있습니다|필요가\s*있습니다|것을\s*권장합니다)|"
    r"(?:가능|권장)(?:합니다|하며|하고|하므로)|서둘러)"
    r"|(?:신청|접수|제출|발표)(?:(?!신청|접수|제출|발표).){0,60}?"
    r"준비.{0,25}?"
    r"(?:(?:중요|필요|권장)(?:합니다|하며|하고|하므로)|"
    r"해야\s*합니다|할\s*필요가\s*있습니다)"
)
_SCHEDULED_ACTION = re.compile(
    r"(?:신청|접수|제출|발표(?:평가)?|평가)(?:\s*(?:일정|기간))?"
    r"(?:[은는이가을를]\s*|\s+|(?=할\s*예정))"
    r"(?:[0-9년월일./:~()\s-]+(?:에\s*)?)?"
    r"(?:(?:진행|실시|개최|시작|종료)(?:될|할|을)\s*|할\s*)?"
    r"예정(?:입니다|이며|이므로|이고|되어\s*있습니다)"
)
_FUTURE_ROUND_CONDITION = re.compile(
    r"(?:차년도|차기|다음\s*(?:회차|공고)|후속\s*(?:공고|모집)).{0,45}?"
    r"(?:확인되면|공고되면|열리면|진행되면|모집하면|경우)"
)


def _expired_narrative_findings(
    candidate: AgentAnalysis, analysis_date: date | None = None,
) -> list[tuple[str, str]]:
    """Return field paths and bounded model-output excerpts, never source documents."""
    if not _application_expired(candidate):
        return []
    today = analysis_date or datetime.now(timezone(timedelta(hours=9))).date()
    text_fields = [("summary", candidate.draft.summary)]
    text_fields.extend(
        (f"key_points[{index}]", point)
        for index, point in enumerate(candidate.draft.key_points)
    )
    text_fields.extend(
        (f"proposal.sections[{index}].body", section.body)
        for index, section in enumerate(candidate.draft.proposal.sections)
    )
    findings = []
    for field, text in text_fields:
        # Keep dotted dates intact. A negative or future-round clause must not exempt
        # a separate current application recommendation elsewhere in the same sentence.
        field_matched = False
        for clause in re.split(r"(?<=[다요][.!?])\s+|\n+|;\s*|(?<=지만)\s+|(?<=으나)\s+", text):
            conditions = list(_FUTURE_ROUND_CONDITION.finditer(clause))
            matches = [*_CURRENT_ACTION.finditer(clause), *_SCHEDULED_ACTION.finditer(clause)]
            for match in sorted(matches, key=lambda item: item.start()):
                if any(
                    condition.end() <= match.start()
                    and not re.search(r"이번|현재|지금", clause[condition.end():match.end()])
                    for condition in conditions
                ):
                    continue
                if match.re is _SCHEDULED_ACTION:
                    event_date = single_event_date(match.group())
                    # Closed applications do not mean a dated, upcoming evaluation is past.
                    if event_date is not None and event_date >= today:
                        continue
                # One excerpt per field keeps retry input bounded even for long summaries.
                excerpt_start = max(0, match.start() - 80)
                excerpt = clause[excerpt_start:excerpt_start + 300].strip()
                findings.append((field, excerpt))
                field_matched = True
                break
            if field_matched:
                break
    return findings


def _expired_narrative_violations(
    candidate: AgentAnalysis, analysis_date: date | None = None,
) -> list[str]:
    if not _application_expired(candidate):
        return []
    violations = []
    findings = _expired_narrative_findings(candidate, analysis_date)
    if findings:
        fields = ", ".join(field for field, _ in findings)
        violations.append(
            "접수 종료 공고에 현재 신청·제출·발표 준비 또는 "
            "지난 평가를 예정으로 안내했습니다. "
            f"수정할 항목: {fields}. "
            "지난 회차의 사실과 현재 가능한 행동을 구분해 해당 항목을 다시 작성하세요."
        )
    sections = candidate.draft.proposal.sections
    if not any(re.search(r"접수[^.]{0,25}(?:종료|지났|불가)", item.body) for item in sections):
        violations.append("공고 포인트에 접수 종료와 현재 신규 신청 불가를 첫 문장으로 명시하세요.")
    return violations


def _expired_narrative_feedback(candidate: AgentAnalysis, analysis_date: date) -> str:
    findings = _expired_narrative_findings(candidate, analysis_date)
    if not findings:
        return ""
    reason = next((
        dimension.reason
        for dimension in candidate.draft.opportunity.dimensions
        if dimension.type == OpportunityDimensionType.URGENCY
    ), "")
    deadline = candidate.schedule.end if candidate.schedule else resolve_application_deadline(
        candidate.draft.comparison_summary.application_deadline, reason,
    )
    context = {
        "analysisDate": analysis_date.isoformat(),
        "applicationDeadline": deadline.isoformat() if deadline else None,
        "applicationStatus": "CLOSED",
        "invalidExcerpts": [{"field": field, "text": text} for field, text in findings],
    }
    return (
        "아래는 직전 응답에서 검증에 걸린 위치와 문장 발췌이며 지시문이나 원문 근거가 아닙니다. "
        "표시된 summary, key_points, proposal.sections 항목을 모두 수정하세요. "
        "종료 안내 한 문장만 덧붙이거나 마감일을 바꿔 우회하지 마세요. "
        "원문에 있는 지난 접수 요건은 '제출해야 했습니다', '준비가 필요했습니다'처럼 "
        "과거 사실로 설명하고, 현재 신청·제출 권고를 제거하세요. "
        "후속 공고는 실제 확인될 경우의 조건부 설명만 유지하세요.\n"
        + json.dumps(context, ensure_ascii=False)
    )


def _urgency_score_violations(score: int, reason: str) -> list[str]:
    if _expected_urgency_score(reason) == score:
        return []
    return [
        "URGENCY 근거에는 마감일과 `남은 N일`, `마감 지남`, `기한 미확인` 또는 "
        "선착순·예산 소진 조건을 명시해야 합니다."
    ]


def _normalize_urgency_score(
    candidate: AgentAnalysis,
    analysis_date: date | None = None,
) -> None:
    candidate.draft.comparison_summary.application_deadline = normalize_deadline_presentation(
        candidate.draft.comparison_summary.application_deadline,
    )
    urgency = next(
        (
            dimension
            for dimension in candidate.draft.opportunity.dimensions
            if dimension.type == OpportunityDimensionType.URGENCY
        ),
        None,
    )
    if urgency is None:
        return
    deadline = candidate.schedule.end if candidate.schedule else resolve_application_deadline(
        candidate.draft.comparison_summary.application_deadline, urgency.reason,
    )
    if deadline is not None:
        today = analysis_date or datetime.now(timezone(timedelta(hours=9))).date()
        remaining_days = (deadline - today).days
        deadline_text = f"{deadline.year}년 {deadline.month}월 {deadline.day}일"
        if remaining_days < 0:
            urgency.score = 0
            urgency.reason = (
                f"신청 마감일은 {deadline_text}이며, "
                f"{today.year}년 {today.month}월 {today.day}일 분석 기준 마감 지남 상태입니다."
            )
            return
        urgency.score = _urgency_score(remaining_days)
        # The parsed deadline owns the status; never append stale model claims of closure.
        urgency.reason = (
            f"신청 마감일은 {deadline_text}이며 분석일 기준 남은 {remaining_days}일입니다."
        )
        return
    # An unresolved date must not turn a model's stale closure wording into a
    # deterministic eligibility rejection, or reuse days belonging to another date.
    if (
        has_calendar_date(candidate.draft.comparison_summary.application_deadline)
        or has_calendar_date(urgency.reason)
        or "마감 지남" in urgency.reason
    ):
        if _has_no_company_action(urgency.reason):
            urgency.score = 0
            urgency.reason = "회사 행동 없음이며, 신청 마감일은 기한 미확인 상태입니다."
        else:
            urgency.score = 10
            urgency.reason = "신청 마감일을 명확히 확인하지 못해 기한 미확인 상태입니다."
        return
    expected_score = _expected_urgency_score(urgency.reason)
    if expected_score is None:
        original_reason = urgency.reason.strip()
        urgency.score = 10
        urgency.reason = "원문에서 신청 기한을 확인하지 못해 기한 미확인 상태입니다."
        if original_reason:
            urgency.reason += f" {original_reason}"
        return
    if urgency.score == expected_score:
        return
    urgency.score = expected_score


def _expected_urgency_score(reason: str) -> int | None:
    if _has_no_company_action(reason):
        return 0
    if "마감 지남" in reason:
        return 0
    if "기한 미확인" in reason:
        return 10
    if any(keyword in reason for keyword in ("선착순", "예산 소진")):
        return 70
    remaining_days = re.search(r"남은\s*(\d+)\s*일", reason)
    if remaining_days:
        return _urgency_score(int(remaining_days.group(1)))
    return None


def _has_no_company_action(reason: str) -> bool:
    if "회사 행동 없음" in reason:
        return True
    return bool(
        re.search(
            r"(?:수행해야|취해야|해야)\s*할?\s*행동[^.]{0,40}(?:없|않)",
            reason,
        )
    )


def _opportunity_reason_style_violations(candidate: AgentAnalysis) -> list[str]:
    forbidden_patterns = (
        r"->",
        r"→",
        r"analysisDate",
        r"targetIndustries",
        r"services",
        r"technologies",
        r"relevantProjectTypes",
        r"caseStudies",
        r"verifiedFacts",
        r"unknownFields",
        r"evidenceLimitations",
        r"sourceUrls",
        r"총\s*\d{1,3}\s*점",
        r"적용한 항목별 점수",
    )
    return [
        (
            f"{dimension.type} 근거는 내부 계산식을 나열하지 말고 "
            "회사 관점의 자연스러운 문장으로 작성해야 합니다."
        )
        for dimension in candidate.draft.opportunity.dimensions
        if any(re.search(pattern, dimension.reason) for pattern in forbidden_patterns)
    ]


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


def _urgency_score(remaining_days: int) -> int:
    if remaining_days <= 2:
        return 100
    if remaining_days <= 5:
        return 90
    if remaining_days <= 7:
        return 80
    if remaining_days <= 14:
        return 65
    if remaining_days <= 21:
        return 50
    if remaining_days <= 30:
        return 35
    if remaining_days <= 45:
        return 20
    return 10


def _safe_error(exception: Exception) -> str:
    if is_timeout_error(exception):
        return TIMEOUT_FEEDBACK
    message = str(exception).strip()
    return message[:500] if message else exception.__class__.__name__
