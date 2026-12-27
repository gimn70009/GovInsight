import asyncio
import logging
from typing import Protocol
from uuid import UUID

from app.core.openai_models import OpenAIEmbeddings
from app.domains.analysis.clients import AnalysisResultClient, AnalysisResultClientError
from app.domains.analysis.config import AnalysisConfigurationError, AnalysisSettings
from app.domains.analysis.proposals.drafting import (
    LangChainProposalGenerationRunner,
    TwoStageAnalysisWorkflow,
    _requires_proposal_generation,
    apply_proposal_generation_reason,
)
from app.domains.analysis.schemas.delivery import (
    AnalysisFailureResult,
    AnalysisResultRequest,
    LegalReviewResult,
    ProposalResultRequest,
    ProposalUpdateResult,
)
from app.domains.analysis.schemas.request import (
    AnalysisDocumentRequest,
    AnalysisJobRequest,
    AnalysisScope,
)
from app.domains.analysis.schemas.result import (
    PREPARATION_SCHEMA_VERSION,
    DocumentAnalysisResult,
    ProposalDraftStatus,
)
from app.domains.analysis.workflow.agent import LangChainAnalysisRunner
from app.domains.analysis.workflow.graph import AnalysisWorkflowError, DocumentAnalysisWorkflow
from app.domains.analysis.workflow.search_text import build_search_profile

logger = logging.getLogger(__name__)


class AnalysisWorkflow(Protocol):
    async def analyze(
        self,
        document: AnalysisDocumentRequest,
    ) -> DocumentAnalysisResult | LegalReviewResult: ...


async def run_analysis_job(job_id: UUID, request: AnalysisJobRequest) -> None:
    logger.info(
        "AI 분석 백그라운드 작업 시작. run_id=%s job_id=%s document_count=%s",
        request.run_id,
        job_id,
        len(request.documents),
    )

    try:
        settings = AnalysisSettings.from_env()
        analysis_runner = LangChainAnalysisRunner(settings)
        base_workflow = DocumentAnalysisWorkflow(
            runner=analysis_runner,
            max_attempts=settings.max_attempts,
        )
        proposal_runner = LangChainProposalGenerationRunner(settings)
    except AnalysisConfigurationError as exception:
        logger.error(
            "AI 분석 설정 오류. run_id=%s job_id=%s error=%s",
            request.run_id,
            job_id,
            exception,
        )
        return

    outcomes, failures = await _analyze_documents(
        _ScopedAnalysisWorkflow(base_workflow, analysis_runner),
        request.documents,
        settings.concurrency,
    )
    results = [item for item in outcomes if isinstance(item, DocumentAnalysisResult)]
    legal_results = [item for item in outcomes if isinstance(item, LegalReviewResult)]
    await _attach_similarity_embeddings(results, request.documents, settings)
    documents_by_version = {document.version_id: document for document in request.documents}
    for result in results:
        document = documents_by_version.get(result.version_id)
        if document is not None:
            apply_proposal_generation_reason(result, document)
    _mark_generating_proposals(results, request.documents)
    for result in results:
        logger.info(
            "AI 문서 분석 완료. run_id=%s job_id=%s detection_id=%s "
            "version_id=%s importance=%s used_tools=%s",
            request.run_id,
            job_id,
            result.detection_id,
            result.version_id,
            result.importance,
            ",".join(result.used_tools),
        )
    for failure in failures:
        logger.error(
            "AI 문서 분석 실패. run_id=%s job_id=%s detection_id=%s version_id=%s error=%s",
            request.run_id,
            job_id,
            failure.detection_id,
            failure.version_id,
            failure.error_message,
        )

    delivery_request = AnalysisResultRequest(
        run_id=request.run_id,
        job_id=job_id,
        results=results,
        failures=failures,
        legal_results=legal_results,
    )
    try:
        result_client = AnalysisResultClient(
            max_attempts=settings.result_delivery_max_attempts
        )
        response = await result_client.send(delivery_request)
        logger.info(
            "AI 분석 결과 전달 완료. run_id=%s job_id=%s "
            "stored_count=%s duplicate_count=%s failed_count=%s",
            request.run_id,
            job_id,
            response.data.stored_analysis_count,
            response.data.duplicate_analysis_count,
            response.data.failed_analysis_count,
        )
    except AnalysisResultClientError as exception:
        logger.error(
            "AI 분석 결과 전달 실패. run_id=%s job_id=%s success_count=%s failed_count=%s error=%s",
            request.run_id,
            job_id,
            len(results),
            len(failures),
            exception,
        )
        return

    try:
        await _generate_and_deliver_proposals(
            job_id,
            request,
            results,
            proposal_runner,
            result_client,
            settings.concurrency,
        )
    except AnalysisResultClientError as exception:
        logger.error(
            "사업 제안 결과 전달 실패. run_id=%s job_id=%s error=%s",
            request.run_id,
            job_id,
            exception,
        )


def _mark_generating_proposals(
    results: list[DocumentAnalysisResult],
    documents: list[AnalysisDocumentRequest],
) -> None:
    documents_by_version = {document.version_id: document for document in documents}
    for result in results:
        document = documents_by_version.get(result.version_id)
        if document is None or not _requires_proposal_generation(result, document):
            continue
        result.proposal = result.proposal.model_copy(
            update={
                "draft_status": ProposalDraftStatus.GENERATING,
                "draft_reason": (
                    "공고 분석을 먼저 완료했습니다. 사업 제안은 백그라운드에서 준비하고 있습니다."
                ),
            }
        )


async def _attach_similarity_embeddings(
    results: list[DocumentAnalysisResult],
    documents: list[AnalysisDocumentRequest],
    settings: AnalysisSettings,
) -> None:
    if not results:
        return
    documents_by_version = {document.version_id: document for document in documents}
    profiles: list[str] = []
    target_results: list[DocumentAnalysisResult] = []
    for result in results:
        document = documents_by_version.get(result.version_id)
        if document is None:
            continue
        profile = _build_similarity_profile(document, result)
        if not profile:
            continue
        profiles.append(profile)
        target_results.append(result)

    if not profiles:
        return
    try:
        embeddings = OpenAIEmbeddings(
            model=settings.embedding_model_name,
            api_key=settings.api_key,
            max_retries=1,
            request_timeout=15.0,
        )
        async with asyncio.timeout(30.0):
            vectors = await embeddings.aembed_documents(profiles)
    except Exception as exception:
        logger.warning(
            "유사 공고 임베딩 생성 실패. document_count=%s reason=%s",
            len(profiles),
            type(exception).__name__,
        )
        return

    for result, profile, vector in zip(target_results, profiles, vectors, strict=True):
        result.similarity_profile = profile
        result.similarity_embedding = vector
        result.embedding_model_name = settings.embedding_model_name


def _build_similarity_profile(
    document: AnalysisDocumentRequest,
    result: DocumentAnalysisResult,
) -> str:
    return build_search_profile(
        document.title, document.content_text, result.summary, result.comparison_summary
    )


class _ScopedAnalysisWorkflow:
    def __init__(self, base, legal_runner):
        self.base = base
        self.legal_runner = legal_runner

    async def analyze(self, document):
        if document.analysis_scope == AnalysisScope.LEGAL_ONLY:
            return LegalReviewResult(
                detection_id=document.detection_id, document_id=document.document_id,
                version_id=document.version_id,
                legal_risks=await self.legal_runner.review_legal_only(document),
            )
        return await self.base.analyze(document)


class _CompletedBaseWorkflow:
    def __init__(self, result: DocumentAnalysisResult) -> None:
        self._result = result

    async def analyze(self, _document: AnalysisDocumentRequest) -> DocumentAnalysisResult:
        return self._result


async def _generate_and_deliver_proposals(
    job_id: UUID,
    request: AnalysisJobRequest,
    base_results: list[DocumentAnalysisResult],
    proposal_runner: LangChainProposalGenerationRunner,
    result_client: AnalysisResultClient,
    concurrency: int,
) -> None:
    results_by_version = {result.version_id: result for result in base_results}
    semaphore = asyncio.Semaphore(concurrency)

    async def generate_one(
        document: AnalysisDocumentRequest,
    ) -> ProposalUpdateResult | None:
        base_result = results_by_version.get(document.version_id)
        if base_result is None:
            return None
        workflow = TwoStageAnalysisWorkflow(
            base_workflow=_CompletedBaseWorkflow(base_result.model_copy(deep=True)),
            proposal_runner=proposal_runner,
        )
        async with semaphore:
            completed = await workflow.analyze(document)
        if completed.proposal.preparation_schema_version != PREPARATION_SCHEMA_VERSION:
            return None
        return ProposalUpdateResult(
            detection_id=document.detection_id,
            document_id=document.document_id,
            version_id=document.version_id,
            proposal=completed.proposal,
            used_tools=completed.used_tools,
        )

    pending = [
        asyncio.create_task(generate_one(document)) for document in request.documents
        if (result := results_by_version.get(document.version_id)) is not None
        and result.proposal.draft_status == ProposalDraftStatus.GENERATING
    ]
    updates: list[ProposalUpdateResult] = []
    try:
        for index, future in enumerate(asyncio.as_completed(pending), start=1):
            update = await future
            if update is None:
                continue
            if index == len(pending):
                updates.append(update)
                break
            try:
                await result_client.send_proposals(
                    ProposalResultRequest(
                        run_id=request.run_id, job_id=job_id, results=[update], partial=True,
                    )
                )
            except AnalysisResultClientError:
                # Retry undelivered items with the final completion marker.
                updates.append(update)
    finally:
        for task in pending:
            if not task.done():
                task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    response = await result_client.send_proposals(
        ProposalResultRequest(run_id=request.run_id, job_id=job_id, results=updates)
    )
    logger.info(
        "사업 제안 결과 전달 완료. run_id=%s job_id=%s updated_count=%s",
        request.run_id,
        job_id,
        response.data.updated_proposal_count,
    )


async def _analyze_documents(
    workflow: AnalysisWorkflow,
    documents: list[AnalysisDocumentRequest],
    concurrency: int,
) -> tuple[list[DocumentAnalysisResult | LegalReviewResult], list[AnalysisFailureResult]]:
    semaphore = asyncio.Semaphore(concurrency)

    async def analyze_one(
        document: AnalysisDocumentRequest,
    ) -> tuple[DocumentAnalysisResult | LegalReviewResult | None, AnalysisFailureResult | None]:
        async with semaphore:
            try:
                return await workflow.analyze(document), None
            except AnalysisWorkflowError as exception:
                return None, AnalysisFailureResult(
                    detection_id=document.detection_id,
                    document_id=document.document_id,
                    version_id=document.version_id,
                    error_message=str(exception),
                )
            except Exception:
                logger.exception(
                    "AI 문서 분석 중 예상하지 못한 오류. detection_id=%s version_id=%s",
                    document.detection_id,
                    document.version_id,
                )
                return None, AnalysisFailureResult(
                    detection_id=document.detection_id,
                    document_id=document.document_id,
                    version_id=document.version_id,
                    error_message="AI 문서 분석 중 예상하지 못한 오류가 발생했습니다.",
                )

    outcomes = await asyncio.gather(*(analyze_one(document) for document in documents))
    results = [result for result, _failure in outcomes if result is not None]
    failures = [failure for _result, failure in outcomes if failure is not None]
    return results, failures
