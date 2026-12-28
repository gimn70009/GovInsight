"""Run the document analysis graph and coordinate validation and recovery."""

import logging
import time
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.domains.analysis.schemas.request import AnalysisChangeType, AnalysisDocumentRequest
from app.domains.analysis.schemas.result import (
    AnalysisDraft,
    DocumentAnalysisResult,
    OpportunityDimensionType,
)
from app.domains.analysis.workflow.agent import AgentAnalysis, AnalysisRunner
from app.domains.analysis.workflow.application_schedule import resolve_schedule
from app.domains.analysis.workflow.business_rules import (
    _CLOSED_NARRATIVE_NOTE,
    _OMITTED_NARRATIVE_NOTE,
    AnalysisPath,
    _build_narrative_fallback,
    _business_rule_violations,
    _company_wording,
    _normalize_proposal_document_type,
)
from app.domains.analysis.workflow.business_rules import (
    _normalize_proposal_recommendation as _normalize_proposal_recommendation,
)
from app.domains.analysis.workflow.configured_scoring import finalize_configured_score
from app.domains.analysis.workflow.expired_notice import _expired_narrative_feedback
from app.domains.analysis.workflow.notice_insights import remove_repetitions
from app.domains.analysis.workflow.notice_scope import current_sources
from app.domains.analysis.workflow.profile_checks import apply_profile_checks
from app.domains.analysis.workflow.retry_policy import TIMEOUT_FEEDBACK, is_timeout_error
from app.domains.analysis.workflow.schedule_narrative import reconcile_schedule
from app.domains.analysis.workflow.score_inputs import score_preparation
from app.domains.analysis.workflow.urgency import (
    _normalize_urgency_score as _normalize_urgency_score,
)
from app.domains.analysis.workflow.urgency import _urgency_score as _urgency_score


class AnalysisWorkflowError(RuntimeError):
    pass


logger = logging.getLogger(__name__)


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


def _analysis_path(change_type: AnalysisChangeType) -> AnalysisPath:
    return {
        AnalysisChangeType.NEW_DOCUMENT: "new",
        AnalysisChangeType.UPDATED_DOCUMENT: "updated",
        AnalysisChangeType.UNCHANGED_DOCUMENT: "unchanged",
    }[change_type]


def _safe_error(exception: Exception) -> str:
    if is_timeout_error(exception):
        return TIMEOUT_FEEDBACK
    message = str(exception).strip()
    return message[:500] if message else exception.__class__.__name__
