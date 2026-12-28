"""Coordinate automatic and manual proposal generation and record generation status."""

import asyncio
import json
import logging
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Protocol

from pydantic import ValidationError

from app.core.openai_models import ChatOpenAI
from app.domains.analysis.config import AnalysisSettings
from app.domains.analysis.context.tools import (
    COMPANY_CONTEXT_INSTRUCTIONS,
    NOTICE_APPLICABILITY_INSTRUCTIONS,
    read_company_profile,
)
from app.domains.analysis.evidence.tools import AnalysisToolContext
from app.domains.analysis.proposals.capabilities import (
    company_capability_catalog,
    ground_capability_matches,
)
from app.domains.analysis.proposals.draft_models import (
    AdvisoryOutput,
    ProposalDraftOutput,
    ProposalModelOutput,
    _parse_model_response,
)
from app.domains.analysis.proposals.draft_models import (
    ProposalPreparationModelOutput as ProposalPreparationModelOutput,
)
from app.domains.analysis.proposals.draft_prompts import (
    DRAFT_PROMPT,
    PLAN_INSTRUCTIONS,
    STRATEGY_PROMPT,
    _advisory_focus,
    _compact_analysis_context,
    _plan_focus,
)
from app.domains.analysis.proposals.draft_sources import _build_proposal_source_context
from app.domains.analysis.proposals.draft_sources import _verified_items as _verified_items
from app.domains.analysis.proposals.eligibility_requirements import (
    _extract_high_confidence_requirements as _extract_high_confidence_requirements,
)
from app.domains.analysis.proposals.eligibility_requirements import (
    _is_international_requirement as _is_international_requirement,
)
from app.domains.analysis.proposals.eligibility_requirements import (
    _requirement_kind as _requirement_kind,
)
from app.domains.analysis.proposals.preparation import (
    _align_held_agenda,
    _apply_strategy_eligibility_guardrails,
    _build_preparation_highlights,
    _normalize_preparation_structure,
    _retain_verified_source_references,
    _verify_plan_criteria,
)
from app.domains.analysis.proposals.scoring import score_preparation
from app.domains.analysis.proposals.strategy_evidence import strategy_evidence, verify_strategy
from app.domains.analysis.proposals.submission_review import separate_submission_reviews
from app.domains.analysis.proposals.submission_validation import validate_submission_documents
from app.domains.analysis.schemas.request import AnalysisDocumentRequest
from app.domains.analysis.schemas.result import (
    PREPARATION_SCHEMA_VERSION,
    DocumentAnalysisResult,
    OpportunityDimensionType,
    ProposalDraftStatus,
    ProposalPreparation,
    StrategyDecision,
)
from app.observability.model_calls import ModelCallTrace

logger = logging.getLogger(__name__)

PROPOSAL_CONTEXT_MAX_CHARS = 32_000

PROPOSAL_GENERATION_MIN_COMPANY_FIT = 60
MANUAL_MIN_COMPANY_FIT = 40

CORE_PROPOSAL_SECTION_TITLES = [
    "제안 요약",
    "추천 과제 방향",
    "사업 필요성",
    "회사 수행 역량",
    "목표 및 KPI",
    "추진 계획",
    "기대효과",
    "추가 확인사항",
]


class BaseAnalysisWorkflow(Protocol):
    async def analyze(self, document: AnalysisDocumentRequest) -> DocumentAnalysisResult: ...


class ProposalGenerationRunner(Protocol):
    async def generate(
        self,
        document: AnalysisDocumentRequest,
        analysis: DocumentAnalysisResult,
    ) -> ProposalDraftOutput: ...


class LangChainProposalGenerationRunner:
    def __init__(self, settings: AnalysisSettings) -> None:
        model = ChatOpenAI(
            model=settings.proposal_model_name,
            api_key=settings.api_key,
            timeout=settings.proposal_timeout_seconds,
            max_retries=0,
            reasoning_effort="minimal",
            max_tokens=12_000,
            include_response_headers=True,
        )
        self._draft_model = model.with_structured_output(ProposalModelOutput, include_raw=True)
        self._advisory_model = model.with_structured_output(AdvisoryOutput, include_raw=True)
        self._settings = settings

    async def generate(
        self,
        document: AnalysisDocumentRequest,
        analysis: DocumentAnalysisResult,
    ) -> ProposalDraftOutput:
        trace = ModelCallTrace(
            logger,
            "proposal_generation",
            detection_id=document.detection_id,
            version_id=document.version_id,
            model=getattr(self._settings, "proposal_model_name", "unknown"),
            timeout_seconds=self._settings.proposal_timeout_seconds,
        )
        async with trace.observe():
            trace.stage("input_build")
            context = AnalysisToolContext(
                document=document,
                max_text_chars=self._settings.max_text_chars,
            )
            evidence = strategy_evidence(document, context.company_profile)
            budget = min(self._settings.max_text_chars, PROPOSAL_CONTEXT_MAX_CHARS)
            candidates = evidence.prompt()
            if len(candidates) > budget // 4:
                # Never trade the full source excerpt for a truncated candidate list.
                evidence = replace(evidence, projects=[])
                candidates = evidence.prompt() if budget >= 1500 else ""
            source_context = _build_proposal_source_context(
                document, max(0, budget - len(candidates)),
            )
            capability_catalog = company_capability_catalog(context.company_profile)
            focus = _advisory_focus(analysis, document)
            prompt = STRATEGY_PROMPT + focus if focus else DRAFT_PROMPT
            draft_input = (
                f"{prompt}\n{PLAN_INSTRUCTIONS}\n{COMPANY_CONTEXT_INSTRUCTIONS}\n"
                f"{NOTICE_APPLICABILITY_INSTRUCTIONS}\n\n"
                f"분석 기준일: {datetime.now(timezone(timedelta(hours=9))).date().isoformat()}\n\n"
                f"공고 제목:\n{document.title}\n\n"
                f"현재 모집에 맞춘 제안 방향:\n{_plan_focus(analysis, document)}\n\n"
                f"공고 분석:\n{_compact_analysis_context(analysis)}\n\n"
                f"우리 회사 정보:\n{read_company_profile(context)}\n\n"
                "회사 역량·사례 선택 목록:\n"
                f"{json.dumps(capability_catalog, ensure_ascii=False)}\n\n"
                f"원문에서 추린 세부 과제 후보와 제외 조건:\n{candidates}\n\n"
                f"공고와 첨부파일의 관련 원문:\n{source_context}"
            )
            trace.update(input_chars=len(draft_input), source_chars=len(source_context))
            trace.stage("model_invocation")
            started_at = time.perf_counter()
            logger.info(
                "사업 제안 생성 시작. detection_id=%s input_chars=%s source_chars=%s",
                document.detection_id,
                len(draft_input),
                len(source_context),
            )
            async with asyncio.timeout(self._settings.proposal_timeout_seconds):
                model = self._advisory_model if focus else self._draft_model
                response = await model.ainvoke(
                    draft_input, config={"callbacks": [trace]},
                )
            trace.stage("response_parsing")
            if focus:
                if response.get("parsing_error"):
                    raise response["parsing_error"]
                parsed = AdvisoryOutput.model_validate(response["parsed"])
                strategy = parsed.strategy.model_dump()
                verify_strategy(strategy, evidence)
                strategy["capability_matches"] = ground_capability_matches(
                    strategy["capability_matches"], capability_catalog,
                )
                if strategy["decision"] == StrategyDecision.NO_GO:
                    strategy["plan"] = None
                draft = ProposalDraftOutput(
                    source_attachment_names=[],
                    preparation=ProposalPreparation(
                        strategy=strategy, meeting_agenda=parsed.meeting_agenda,
                        eligibility_checklist=[],
                    ),
                )
                raw_response = response.get("raw")
            else:
                draft, raw_response = _parse_model_response(response, capability_catalog, evidence)
            draft.uses_demo_profile = False
            usage = _token_usage(raw_response)
            logger.info(
                "사업 제안 모델 응답 완료. detection_id=%s elapsed_seconds=%.2f "
                "prompt_tokens=%s completion_tokens=%s total_tokens=%s",
                document.detection_id,
                time.perf_counter() - started_at,
                usage.get("input_tokens"),
                usage.get("output_tokens"),
                usage.get("total_tokens"),
            )
            trace.stage("final_validation")
            _verify_plan_criteria(draft.preparation.strategy.plan, source_context)
            if focus:
                return draft
            _retain_verified_source_references(draft, document, analysis)
            _normalize_preparation_structure(draft)
            draft.preparation.submission_documents, review_notes = validate_submission_documents(
                draft.preparation.submission_documents, document,
            )
            agenda, reviews = separate_submission_reviews(
                draft.preparation.meeting_agenda,
                review_notes,
            )
            draft.preparation.meeting_agenda = agenda
            draft.preparation.submission_review_notes = reviews
            # Revalidate the additive API limits after assigning generated checks.
            draft.preparation = ProposalPreparation.model_validate(draft.preparation.model_dump())
            _apply_strategy_eligibility_guardrails(draft)
            _align_held_agenda(draft.preparation)
            _build_preparation_highlights(draft.preparation)
            score_preparation(draft.preparation)
            return draft


def _token_usage(raw_response: object | None) -> dict[str, int | None]:
    empty = {"input_tokens": None, "output_tokens": None, "total_tokens": None}
    if raw_response is None:
        return empty
    usage = getattr(raw_response, "usage_metadata", None)
    if isinstance(usage, dict):
        return {
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "total_tokens": usage.get("total_tokens"),
        }
    metadata = getattr(raw_response, "response_metadata", None)
    token_usage = metadata.get("token_usage", {}) if isinstance(metadata, dict) else {}
    return {
        "input_tokens": token_usage.get("prompt_tokens"),
        "output_tokens": token_usage.get("completion_tokens"),
        "total_tokens": token_usage.get("total_tokens"),
    }


class TwoStageAnalysisWorkflow:
    def __init__(
        self,
        base_workflow: BaseAnalysisWorkflow,
        proposal_runner: ProposalGenerationRunner,
    ) -> None:
        self._base_workflow = base_workflow
        self._proposal_runner = proposal_runner

    async def analyze(self, document: AnalysisDocumentRequest) -> DocumentAnalysisResult:
        result = await self._base_workflow.analyze(document)
        return await generate_proposal(document, result, self._proposal_runner)


async def generate_proposal(
    document: AnalysisDocumentRequest,
    result: DocumentAnalysisResult,
    runner: ProposalGenerationRunner,
    *,
    manual: bool = False,
) -> DocumentAnalysisResult:
    if not _requires_proposal_generation(result, manual=manual):
        apply_proposal_generation_reason(result)
        return result

    try:
        draft = await runner.generate(document, result)
        focus = _advisory_focus(result, document)
        if focus:
            draft.preparation.eligibility_checklist = []
            draft.preparation.submission_documents = []
            draft.preparation.application_deadline = None
            if draft.preparation.strategy.decision == StrategyDecision.GO:
                draft.preparation.strategy.decision = StrategyDecision.HOLD
            _align_held_agenda(draft.preparation)
        expected_titles = [] if focus else CORE_PROPOSAL_SECTION_TITLES

        result.proposal = result.proposal.model_copy(
            update={
                "draft_status": (
                    ProposalDraftStatus.STRATEGY_READY if focus else ProposalDraftStatus.READY
                ),
                "draft_reason": (
                    focus or "첨부 양식과 공고를 바탕으로 참여 전략과 준비 사항을 정리했습니다."
                ),
                "source_attachment_names": [] if focus else draft.source_attachment_names,
                "template_sections": expected_titles,
                "draft_sections": [],
                "preparation": draft.preparation,
                "uses_demo_profile": (
                    result.proposal.uses_demo_profile or draft.uses_demo_profile
                ),
                "preparation_schema_version": PREPARATION_SCHEMA_VERSION,
            }
        )
        result = DocumentAnalysisResult.model_validate(result.model_dump())
        result.used_tools = list(
            dict.fromkeys(
                [*result.used_tools, "map_proposal_sources", "build_proposal_preparation"]
            )
        )
    except Exception as exception:
        logger.warning(
            "조건부 사업 제안 생성 실패. detection_id=%s version_id=%s error_type=%s",
            document.detection_id,
            document.version_id,
            type(exception).__name__,
        )
        result.proposal = result.proposal.model_copy(
            update={
                "draft_status": ProposalDraftStatus.REVIEW_REQUIRED,
                "draft_reason": (
                    "공고 분석은 완료했지만 지원 준비 정보의 원문 근거를 "
                    f"확정하지 못했습니다. 확인 내용: {_safe_error(exception)}"
                ),
                "source_attachment_names": [],
                "template_sections": [],
                "draft_sections": [],
                "preparation": None,
                "preparation_schema_version": PREPARATION_SCHEMA_VERSION,
            }
        )
    return DocumentAnalysisResult.model_validate(result.model_dump())


def _company_fit(result: DocumentAnalysisResult) -> int:
    return next(
        dimension.score for dimension in result.opportunity.dimensions
        if dimension.type == OpportunityDimensionType.COMPANY_FIT
    )


def _requires_proposal_generation(
    result: DocumentAnalysisResult,
    *,
    manual: bool = False,
) -> bool:
    score = _company_fit(result)
    if manual:
        return MANUAL_MIN_COMPANY_FIT <= score < PROPOSAL_GENERATION_MIN_COMPANY_FIT
    return score >= PROPOSAL_GENERATION_MIN_COMPANY_FIT


def apply_proposal_generation_reason(result: DocumentAnalysisResult) -> None:
    score = _company_fit(result)
    if score >= PROPOSAL_GENERATION_MIN_COMPANY_FIT:
        return
    result.proposal.draft_reason = (
        f"회사 적합도가 {score}점입니다. 필요할 때 사업 제안을 생성할 수 있습니다."
        if score >= MANUAL_MIN_COMPANY_FIT else
        f"회사 적합도가 {score}점으로 사업 제안 생성 기준인 40점에 미달합니다."
    )
    result.proposal.preparation_schema_version = PREPARATION_SCHEMA_VERSION


def _safe_error(exception: Exception) -> str:
    if isinstance(exception, ValidationError):
        return "생성된 지원 준비 정보가 결과 형식 검증을 통과하지 못했습니다."
    message = str(exception).strip()
    if "length limit was reached" in message.casefold():
        return "모델 출력 한도에 도달했습니다."
    if "timed out" in message.casefold() or isinstance(exception, TimeoutError):
        return "사업 제안 생성 제한 시간을 초과했습니다."
    return message[:500] if message else exception.__class__.__name__
