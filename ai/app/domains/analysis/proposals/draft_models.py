"""Proposal output schemas and conversion to a verified draft."""

import logging

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.core.schemas import CamelCaseModel
from app.domains.analysis.proposals.capabilities import ground_capability_matches
from app.domains.analysis.proposals.plan_output import MeetingAgenda, PlanModelOutput
from app.domains.analysis.proposals.strategy_evidence import (
    ProjectChoice,
    ProposedStop,
    StrategyEvidence,
    verify_strategy,
)
from app.domains.analysis.schemas.proposal_plan import ProposalKeyPhrases
from app.domains.analysis.schemas.result import (
    CompanyEvidenceLevel,
    PreparationWorkType,
    ProposalPreparation,
    RequirementLevel,
    RequirementSource,
    RequirementStage,
    StrategyDecision,
)

logger = logging.getLogger("app.domains.analysis.proposals.drafting")


class ProposalDraftOutput(BaseModel):
    uses_demo_profile: bool = False
    source_attachment_names: list[str] = Field(max_length=10)
    preparation: ProposalPreparation


class ProposalChecklistModelOutput(CamelCaseModel):
    """Semantic checklist fields the model decides; calculated fields stay in code."""

    title: str = Field(min_length=2, max_length=150)
    detail: str = Field(min_length=10, max_length=500)
    next_action: str = Field(min_length=5, max_length=300)
    requirement_level: RequirementLevel = RequirementLevel.RECOMMENDED
    stage: RequirementStage = RequirementStage.APPLICATION
    applies_to: str = Field(default="신청기관", min_length=2, max_length=200)
    source: RequirementSource | None = None
    company_evidence_level: CompanyEvidenceLevel = CompanyEvidenceLevel.UNKNOWN
    work_type: PreparationWorkType = PreparationWorkType.OTHER


class ProposalCapabilityModelOutput(CamelCaseModel):
    company_evidence_id: str = Field(min_length=1, max_length=80)
    strategic_interpretation: str = Field(min_length=10, max_length=500)


class ProposalStrategyModelOutput(CamelCaseModel):
    decision: StrategyDecision
    decision_reason: str = Field(min_length=10, max_length=500)
    recommended_project: str = Field(min_length=5, max_length=120)
    recommended_participation: str = Field(min_length=10, max_length=500)
    alternative_participation: str = Field(min_length=10, max_length=500)
    capability_matches: list[ProposalCapabilityModelOutput] = Field(max_length=4)
    stop_criteria: list[ProposedStop] = Field(min_length=1, max_length=4)
    project_choice: ProjectChoice | None = None
    plan: PlanModelOutput | None = None
    key_phrases: ProposalKeyPhrases = Field(default_factory=ProposalKeyPhrases)

    @field_validator("key_phrases", mode="before")
    @classmethod
    def optional_key_phrases(cls, value):
        return value if isinstance(value, (dict, ProposalKeyPhrases)) else {}

    @field_validator("project_choice", mode="wrap")
    @classmethod
    def optional_project_choice(cls, value, handler):
        try:
            return handler(value)
        except ValidationError:
            return None

    @field_validator("plan", mode="wrap")
    @classmethod
    def optional_plan(cls, value, handler):
        # A malformed suggestion must not discard verified checklists or the decision.
        try:
            return handler(value)
        except ValidationError:
            logger.warning("사업 제안의 실행안 형식 오류로 해당 부분만 제외합니다.")
            return None


class ProposalPreparationModelOutput(CamelCaseModel):
    meeting_agenda: MeetingAgenda
    eligibility_checklist: list[ProposalChecklistModelOutput] = Field(max_length=12)
    submission_documents: list[ProposalChecklistModelOutput] = Field(max_length=15)
    application_deadline: str | None = Field(default=None, max_length=10)
    strategy: ProposalStrategyModelOutput


class ProposalModelOutput(BaseModel):
    source_attachment_names: list[str] = Field(min_length=1, max_length=10)
    preparation: ProposalPreparationModelOutput


class AdvisoryOutput(CamelCaseModel):
    meeting_agenda: MeetingAgenda = Field(default_factory=list)
    strategy: ProposalStrategyModelOutput


def _parse_model_response(
    response: object, capability_catalog: dict[str, str],
    evidence: StrategyEvidence | None = None,
) -> tuple[ProposalDraftOutput, object | None]:
    raw_response = None
    parsed: object = response
    if isinstance(response, dict) and "parsed" in response:
        parsing_error = response.get("parsing_error")
        if parsing_error is not None:
            raise parsing_error
        parsed = response.get("parsed")
        raw_response = response.get("raw")
    compact = (
        parsed
        if isinstance(parsed, (ProposalModelOutput, ProposalDraftOutput))
        else ProposalModelOutput.model_validate(parsed)
    )
    payload = compact.model_dump()
    strategy = payload["preparation"]["strategy"]
    if evidence and isinstance(compact, ProposalModelOutput):
        verify_strategy(strategy, evidence)
    if strategy["decision"] == StrategyDecision.NO_GO:
        strategy["plan"] = None
    strategy["capability_matches"] = ground_capability_matches(
        strategy["capability_matches"], capability_catalog,
    )
    return ProposalDraftOutput.model_validate(payload), raw_response
