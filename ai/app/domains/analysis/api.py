from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from app.core.schemas import CamelCaseModel
from app.domains.analysis.config import AnalysisSettings
from app.domains.analysis.context.evaluation_settings import EvaluationSettingsSnapshot
from app.domains.analysis.legal.pair import LegalPairRequest, LegalPairResponse, pair_reviewer
from app.domains.analysis.proposals.drafting import (
    LangChainProposalGenerationRunner,
    _requires_proposal_generation,
    generate_proposal,
)
from app.domains.analysis.proposals.writer import (
    ProposalWriteRequest,
    ProposalWriteResponse,
    TemplateInspectRequest,
    TemplateInspectResponse,
    proposal_writer,
)
from app.domains.analysis.schemas.request import AnalysisDocumentRequest, AnalysisJobRequest
from app.domains.analysis.schemas.response import AnalysisJobAcceptedResponse
from app.domains.analysis.schemas.result import DocumentAnalysisResult, ProposalStrategy
from app.domains.analysis.service import accept_analysis_job
from app.domains.analysis.tasks import run_analysis_job

router = APIRouter(prefix="/internal/monitoring", tags=["internal-analysis"])


@router.post(
    "/analysis-jobs",
    response_model=AnalysisJobAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_analysis_job(
    request: AnalysisJobRequest,
    background_tasks: BackgroundTasks,
) -> AnalysisJobAcceptedResponse:
    response = accept_analysis_job(len(request.documents), request.job_id)
    background_tasks.add_task(run_analysis_job, response.job_id, request)
    return response




@router.post("/legal-pair-review", response_model=LegalPairResponse)
async def compare_legal_pair(request: LegalPairRequest) -> LegalPairResponse:
    return await pair_reviewer.review(request)


@router.post("/proposal-write", response_model=ProposalWriteResponse)
async def write_proposal(request: ProposalWriteRequest) -> ProposalWriteResponse:
    return await proposal_writer.write(request)


@router.post("/proposal-template", response_model=TemplateInspectResponse)
async def inspect_proposal_template(request: TemplateInspectRequest) -> TemplateInspectResponse:
    return await proposal_writer.inspect(request)


class ManualProposalRequest(CamelCaseModel):
    document: AnalysisDocumentRequest
    analysis: DocumentAnalysisResult
    evaluation_settings: EvaluationSettingsSnapshot


@router.post("/proposal-prepare", response_model=ProposalStrategy)
async def prepare_proposal(request: ManualProposalRequest) -> ProposalStrategy:
    document, analysis = request.document, request.analysis
    if (
        document.version_id != analysis.version_id
        or document.document_id != analysis.document_id
        or document.detection_id != analysis.detection_id
        or request.evaluation_settings.revision != analysis.opportunity.settings_revision
        or not _requires_proposal_generation(analysis, document, manual=True)
        or analysis.proposal.preparation is not None
    ):
        raise HTTPException(status_code=409, detail="사업 제안 선택 생성 대상이 아닙니다.")
    document.evaluation_settings = request.evaluation_settings
    result = await generate_proposal(
        document, analysis, LangChainProposalGenerationRunner(AnalysisSettings.from_env()),
        manual=True,
    )
    if result.proposal.preparation is None:
        raise HTTPException(status_code=502, detail="사업 제안을 준비하지 못했습니다.")
    return result.proposal
