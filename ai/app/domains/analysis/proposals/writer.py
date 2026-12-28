"""Selected-template drafting with verified headings and company evidence."""

import asyncio
import hashlib
import json
import logging
import time
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel

from app.core.openai_models import ChatOpenAI
from app.domains.analysis.config import AnalysisSettings
from app.domains.analysis.context.evaluation_settings import (
    EvaluationSettingsSnapshot,
    profile_for_settings,
)
from app.domains.analysis.context.tools import (
    COMPANY_CONTEXT_INSTRUCTIONS,
    NOTICE_APPLICABILITY_INSTRUCTIONS,
    serialize_company_profile,
)
from app.domains.analysis.proposals.guidance import ProposalGuidanceError
from app.domains.analysis.proposals.korean import KoreanBodyFormatError
from app.domains.analysis.proposals.language import template_writing_language
from app.domains.analysis.proposals.outline import heading_candidates
from app.domains.analysis.proposals.writing_models import (
    MAX_TEMPLATE_CHARS,
    ProposalWriteResponse,
    SectionedProposal,
    TemplateInspectRequest,
    TemplateInspectResponse,
    TemplateOutline,
    TemplateSection,
    TemplateSelectionOutput,
    writing_schema,
)
from app.domains.analysis.proposals.writing_models import GeneratedProposal as GeneratedProposal
from app.domains.analysis.proposals.writing_models import (
    ProposalWriteRequest as ProposalWriteRequest,
)
from app.domains.analysis.proposals.writing_models import WrittenProposal as WrittenProposal
from app.domains.analysis.proposals.writing_prompts import (
    OUTLINE_INSTRUCTIONS,
    writing_instructions,
)
from app.domains.analysis.proposals.writing_prompts import (
    WRITING_INSTRUCTIONS as WRITING_INSTRUCTIONS,
)
from app.domains.analysis.proposals.writing_validation import (
    correction_messages,
    guidance_repair_targets,
    korean_repair_targets,
    merge_korean_repairs,
    selected_outline,
    validation_hint,
    verify_outline,
    verify_writing,
)
from app.domains.analysis.proposals.writing_validation import (
    normalize_draft_body as normalize_draft_body,
)
from app.domains.analysis.workflow.retry_policy import is_timeout_error
from app.domains.monitoring.parsers.proposal_ocr import supplement_for_form

logger = logging.getLogger(__name__)

BATCH_SIZE = 4


def draft_profile(settings: EvaluationSettingsSnapshot | None, today: str) -> dict:
    profile = profile_for_settings(settings, date.fromisoformat(today))
    return json.loads(serialize_company_profile(profile))


def company_evidence(profile: dict) -> list[str]:
    evidence = []

    def visit(value, path):
        if isinstance(value, dict):
            for key, item in value.items():
                if key not in {
                    "sourceUrls", "usagePolicy", "dataType", "isVerifiedCompanyFact", "demoProfile",
                }:
                    visit(item, f"{path}.{key}" if path else key)
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                visit(item, f"{path}[{index}]")
        elif isinstance(value, str) and value.strip() and (
            len(value) >= 20 or path.split("[")[0] in {
                "companyName", "description", "location", "businessAreas", "technologies",
                "caseStudies", "verifiedFacts", "services",
            }
        ):
            # Evidence cards show substantive facts, not internal IDs or isolated role labels.
            evidence.append(f"{path}: {value}")

    # Prefer operational evidence. Profile fields may repeat the same service or industry.
    keys = ("caseStudies", "technologies", "services", "description", "businessAreas",
            "verifiedFacts", "companyName", "location")
    for key in dict.fromkeys([*keys, *profile]):
        if key not in {"targetIndustries", "relevantProjectTypes", "demoProfile", "sourceUrls",
                       "usagePolicy", "dataType", "isVerifiedCompanyFact"}:
            visit(profile.get(key), key)
    distinct = {}
    for item in evidence:
        distinct.setdefault(item.split(": ", 1)[1], item)
    return list(distinct.values())


class ProposalWriter:
    def __init__(self):
        self.cache = OrderedDict()
        self.inflight = {}
        self.semaphore = asyncio.Semaphore(2)
        self.template_cache = OrderedDict()
        self.template_inflight = {}
        self.template_semaphore = asyncio.Semaphore(2)

    async def write(self, request):
        day = datetime.now(timezone(timedelta(hours=9))).date().isoformat()
        profile = draft_profile(request.evaluation_settings, day)
        try:
            settings = AnalysisSettings.from_env()
        except Exception:
            return ProposalWriteResponse(
                status="UNAVAILABLE",
                message="초안 생성 설정을 확인해 주세요.",
            )
        key = hashlib.sha256(
            json.dumps(
                [request.model_dump(mode="json"), profile, day, settings.proposal_model_name,
                 "selected-company-prose-v3"],
                ensure_ascii=False,
                sort_keys=True,
            ).encode()
        ).hexdigest()
        now = time.monotonic()
        for stale in [item for item, value in self.cache.items() if value[0] <= now]:
            self.cache.pop(stale)
        if not request.generation_id and key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key][1]
        if key not in self.inflight:
            if len(self.inflight) >= 8:
                return ProposalWriteResponse(
                    status="UNAVAILABLE",
                    message="다른 초안을 작성 중입니다. 잠시 후 다시 시도해 주세요.",
                )
            task = asyncio.create_task(self._generate(key, request, profile, settings, day))
            self.inflight[key] = task
            task.add_done_callback(lambda done: self.inflight.pop(key, None))
        return await asyncio.shield(self.inflight[key])

    async def _generate(self, key, request, profile, settings, day):
        started = time.monotonic()
        try:
            async with asyncio.timeout(min(settings.proposal_timeout_seconds, 180)):
                async with self.semaphore:
                    response = await self._compose(request, profile, settings, day)
        except Exception as exception:
            logger.warning("제안 본문 생성 실패 reason=%s detail=%s",
                           type(exception).__name__, validation_hint(exception))
            response = ProposalWriteResponse(
                status="UNAVAILABLE",
                file_name=request.file_name,
                message=(
                    "초안 작성 제한 시간을 초과했습니다. 잠시 후 다시 시도해 주세요."
                    if is_timeout_error(exception)
                    else "초안의 분량·문체·근거 검증을 완료하지 못했습니다. 다시 시도해 주세요."
                    if isinstance(exception, ValueError)
                    else "초안 작성을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요."
                ),
            )
        if response.status == "COMPLETED" and not request.generation_id:
            self.cache[key] = (time.monotonic() + 3600, response)
            while len(self.cache) > 64:
                self.cache.popitem(last=False)
        logger.info(
            "제안 본문 완료 status=%s elapsed_seconds=%.3f",
            response.status,
            time.monotonic() - started,
        )
        return response

    async def _compose(self, request, profile, settings, day):
        model = ChatOpenAI(
            model=settings.proposal_model_name,
            api_key=settings.api_key,
            timeout=150,
            max_retries=0,
            reasoning_effort="minimal",
            max_tokens=8500,
        )
        logger.info("제안 모델 설정 model=%s", settings.proposal_model_name)
        if request.verified_sections:
            outline = verify_outline(TemplateOutline(
                is_writing_template=True, sections=request.verified_sections
            ), request.template_text)
        elif request.generation_id:
            if not request.previous_sections:
                raise ValueError("재작성할 저장 초안의 항목이 없습니다.")
            # The backend supplies these fields from the saved draft, not the browser.
            # Verify the original evidence without asking the model to reclassify it.
            outline = verify_outline(TemplateOutline(
                is_writing_template=True,
                sections=[TemplateSection(
                    title=item.title, source_quote=item.source_quote,
                    selection_reason=item.selection_reason,
                ) for item in request.previous_sections],
            ), request.template_text)
        else:
            outline, _ = await self._template_outline(model, request, settings.proposal_model_name)
        if request.selected_titles is not None:
            wanted = set(request.selected_titles)
            outline = [item for item in outline if item.title in wanted]
            if len(outline) != len(request.selected_titles):
                return ProposalWriteResponse(
                    status="NEEDS_TEMPLATE", file_name=request.file_name,
                    message="선택한 항목이 변경되었습니다. 양식을 다시 확인해 주세요.",
                )
        language = template_writing_language(request.file_name, request.template_text)
        if not outline:
            return ProposalWriteResponse(
                status="NEEDS_TEMPLATE",
                file_name=request.file_name,
                message=(
                    "선택한 파일에서 작성 항목을 확인하지 못했습니다. "
                    "사업계획서나 제안서 양식을 선택해 주세요."
                ),
            )
        evidence = company_evidence(profile)
        if request.evaluation_settings is not None:
            # Limitations still constrain the prompt but cannot substantiate a capability.
            evidence = [fact for fact in evidence
                        if not fact.startswith(("evidenceLimitations[", "unknownFields["))]
        titles = [section.title for section in outline]
        sections = []
        notes = []
        for start in range(0, len(outline), BATCH_SIZE):
            batch = outline[start:start + BATCH_SIZE]
            draft = await self._write_batch(
                model, request, profile, evidence, day, language, titles, batch
            )
            sections.extend(draft.sections)
            if draft.message and draft.message not in notes:
                notes.append(draft.message)
        return ProposalWriteResponse(
            status="COMPLETED", file_name=request.file_name,
            sections=sections, message=" ".join(notes),
        )

    async def _write_batch(self, model, request, profile, evidence, day, language, titles, outline):
        payload = json.dumps(
            {
                "today": day,
                "notice_title": request.title,
                "notice_text": request.notice_text,
                "selected_template": request.file_name,
                "selected_outline": titles,
                "writing_language": language,
                "rewrite_feedback": request.feedback,
                "previous_sections": [item.model_dump() for item in request.previous_sections],
                "template_text": request.template_text,
                "sections": [
                    {"section_id": index, **item.model_dump()}
                    for index, item in enumerate(outline, 1)
                ],
                "company_profile": profile,
                "company_evidence": [
                    {"id": index, "fact": fact} for index, fact in enumerate(evidence, 1)
                ],
            },
            ensure_ascii=False,
        )
        messages = [
            (
                "system",
                writing_instructions(language)
                + "\n"
                + (
                    COMPANY_CONTEXT_INSTRUCTIONS.replace("'우리 회사는'", "'our company'")
                    if language == "en"
                    else COMPANY_CONTEXT_INSTRUCTIONS
                )
                + "\n"
                + NOTICE_APPLICABILITY_INSTRUCTIONS,
            ),
            ("human", payload),
        ]
        # Outline repair must not consume the body's one validation repair opportunity.
        # The whole operation remains bounded by the existing 180-second deadline.
        writing_attempts = 2
        repair_original = None
        repair_ids = set()
        repair_mode = "generate"
        style_fallback = None
        for attempt in range(writing_attempts):
            output = None
            validated_draft = None
            try:
                logger.info(
                    "제안 생성 단계 stage=body attempt=%s language=%s sections=%s mode=%s",
                    attempt + 1, language, len(repair_ids) if repair_original else len(outline),
                    repair_mode,
                )
                section_ids = repair_ids if repair_original else range(1, len(outline) + 1)
                writer = model.with_structured_output(writing_schema(section_ids))
                output = await writer.ainvoke(messages)
                if isinstance(output, SectionedProposal):
                    output = output.as_proposal()
                elif isinstance(output, BaseModel):
                    output = output.model_dump()
                if repair_original is not None:
                    output = merge_korean_repairs(repair_original, output, repair_ids)
                # Validate all hard requirements before optional style repair.
                validated_draft = verify_writing(
                    output, outline, evidence, request.file_name, False,
                    language, check_korean_style=False,
                )
                return verify_writing(
                    output, outline, evidence, request.file_name, False, language
                )
            except Exception as exception:
                logger.warning("제안 검증 실패 stage=body attempt=%s detail=%s",
                               attempt + 1, validation_hint(exception))
                if isinstance(exception, KoreanBodyFormatError) and validated_draft is not None:
                    if style_fallback is None:
                        style_fallback = validated_draft.model_copy(update={"message": " ".join(
                            part for part in (
                                validated_draft.message,
                                "초안을 생성했습니다. 일부 문장 표현은 제출 전에 다듬어 주세요.",
                            ) if part
                        )})
                if attempt + 1 == writing_attempts or not isinstance(exception, ValueError):
                    if style_fallback is not None:
                        logger.info("제안 문체 보완 미완료: 필수 검증을 통과한 원본 초안 보존")
                        return style_fallback
                    raise
                targets = []
                if isinstance(exception, ProposalGuidanceError):
                    targets = guidance_repair_targets(output, outline, language)
                    repair_mode = "guidance_repair"
                elif isinstance(exception, KoreanBodyFormatError):
                    targets = korean_repair_targets(output)
                    repair_mode = "style_repair"
                if targets:
                    repair_original = output
                    repair_ids = {item["section_id"] for item in targets}
                    logger.info(
                        "제안 본문 보완 준비 mode=%s section_ids=%s",
                        repair_mode, sorted(repair_ids),
                    )
                correction_messages(messages, output, exception, targets)
        raise ValueError("초안 검증을 완료하지 못했습니다.")


    async def inspect(self, request: TemplateInspectRequest) -> TemplateInspectResponse:
        try:
            settings = AnalysisSettings.from_env()
            model = ChatOpenAI(
                model=settings.proposal_model_name, api_key=settings.api_key,
                timeout=80, max_retries=0, reasoning_effort="minimal", max_tokens=6500,
            )
            supplement = await supplement_for_form(request, MAX_TEMPLATE_CHARS)
            if supplement:
                request = request.model_copy(update={
                    "template_text": request.template_text + "\n\n" + supplement
                })
            outline, _ = await self._template_outline(model, request, settings.proposal_model_name)
            return TemplateInspectResponse(
                status="WRITABLE" if outline else "NOT_WRITABLE",
                section_titles=[section.title for section in outline],
                verified_sections=outline,
                supplement=supplement if outline else "",
                message=(
                    "" if outline
                    else "본문에서 사업·연구·협력 내용을 서술할 작성란을 확인하지 못했습니다."
                ),
            )
        except Exception as exception:
            logger.warning("양식 확인 실패 reason=%s detail=%s",
                           type(exception).__name__, validation_hint(exception))
            return TemplateInspectResponse(
                status="UNAVAILABLE",
                message="작성란 확인을 완료하지 못했습니다. 다시 확인해 주세요.",
            )

    async def _template_outline(self, model, request, model_name):
        key = hashlib.sha256(json.dumps(
            [request.file_name, request.template_text, model_name, OUTLINE_INSTRUCTIONS],
            ensure_ascii=False,
        ).encode()).hexdigest()
        now = time.monotonic()
        for stale in [item for item, value in self.template_cache.items() if value[0] <= now]:
            self.template_cache.pop(stale)
        if key in self.template_cache and not getattr(request, "force_refresh", False):
            self.template_cache.move_to_end(key)
            logger.info("제안 생성 단계 stage=outline mode=cached")
            return self.template_cache[key][1], 0
        if key not in self.template_inflight:
            if len(self.template_inflight) >= 8:
                raise RuntimeError("template inspection capacity")
            task = asyncio.create_task(self._inspect_template(key, model, request))
            self.template_inflight[key] = task
            task.add_done_callback(lambda done: self._finish_inspection(key, done))
        return await asyncio.shield(self.template_inflight[key])

    def _finish_inspection(self, key, task):
        self.template_inflight.pop(key, None)
        # A disconnected HTTP caller must not leave an unobserved task exception.
        if not task.cancelled():
            task.exception()

    async def _inspect_template(self, key, model, request):
        async with asyncio.timeout(90):
            async with self.template_semaphore:
                outline, calls = await self._select_outline(model, request)
        self.template_cache[key] = (time.monotonic() + 3600, outline)
        while len(self.template_cache) > 128:
            self.template_cache.popitem(last=False)
        return outline, calls

    async def _select_outline(self, model, request):
        candidates = heading_candidates(request.template_text)
        if not candidates:
            return [], 0
        allowed = {item["line"] for item in candidates}
        lines = request.template_text.splitlines()
        instructions = OUTLINE_INSTRUCTIONS
        if getattr(request, "force_refresh", False):
            instructions += (
                "\n재검토입니다. 뒷부분의 별지, 표에서 분리된 셀과 작성 예시 아래의 실제 "
                "응답란을 한 번 더 대조하고 작성 근거가 없는 제목은 제외합니다."
            )
        messages = [("system", instructions), ("human", json.dumps(
            {"file_name": request.file_name, "document_text": request.template_text,
             "heading_candidates": candidates},
            ensure_ascii=False,
        ))]
        selector = model.with_structured_output(TemplateSelectionOutput)
        for attempt in range(2):
            output = None
            try:
                logger.info("제안 생성 단계 stage=outline attempt=%s candidates=%s",
                            attempt + 1, len(candidates))
                output = await selector.ainvoke(messages)
                selection = TemplateSelectionOutput.model_validate(output)
                if not selection.is_writing_template:
                    return [], attempt + 1
                retained = []
                for item in selection.sections:
                    ids = item.heading_line_ids
                    if (ids != list(range(ids[0], ids[-1] + 1))
                            or not 1 <= ids[0] <= ids[-1] <= len(lines)):
                        raise ValueError("제공된 원문 줄 번호로 제목을 선택해야 합니다.")
                    if all(index in allowed for index in ids):
                        retained.append(item)
                    else:
                        logger.info("제안 제목 제외 stage=outline line_ids=%s", ids)
                selection = selection.model_copy(update={"sections": retained})
                outline = selected_outline(selection, request.template_text)
                if not outline:
                    # A positive decision with no verified source heading is a validation
                    # failure, not proof that this attachment is not a form.
                    raise ValueError("작성 지침이 있는 서술형 제목 후보를 다시 확인해야 합니다.")
                return outline, attempt + 1
            except ValueError as exception:
                logger.warning("제안 검증 실패 stage=outline attempt=%s detail=%s",
                               attempt + 1, validation_hint(exception))
                if attempt:
                    raise
                correction_messages(messages, output, exception)
        raise ValueError("초안 검증을 완료하지 못했습니다.")


proposal_writer = ProposalWriter()
