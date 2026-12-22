"""Evidence judgments for configured scoring; points and dates are code-owned."""

from typing import Literal

from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema


class ProfileCheck(BaseModel):
    kind: Literal["TYPE", "AGE", "CERT"]
    requirement: str = Field(min_length=2, max_length=45)
    basis: Literal["TODAY", "DEADLINE", "PUBLISHED"]
    scope: Literal["REQUIRED", "OPTIONAL", "OTHER_ROLE"] = "REQUIRED"


class EligibilityEvidence(BaseModel):
    status: Literal["CONFIRMED", "UNKNOWN", "UNMET"]
    evidence: str = Field(min_length=5, max_length=90)
    checks: list[ProfileCheck] = Field(default_factory=list, max_length=6)


class TechnologyEvidence(BaseModel):
    status: Literal["DIRECT", "MOST", "PARTNER", "PARTIAL", "UNKNOWN"]
    evidence: str = Field(min_length=5, max_length=90)


class ExperienceEvidence(BaseModel):
    status: Literal["VERIFIED", "REGISTERED", "NONE"]
    evidence: str = Field(min_length=5, max_length=90)


class StaffingEvidence(BaseModel):
    status: Literal["AVAILABLE", "UNKNOWN", "UNAVAILABLE"]
    evidence: str = Field(min_length=5, max_length=90)


class PrerequisiteEvidence(BaseModel):
    status: Literal["CONFIRMED", "UNKNOWN", "UNMET"]
    partner: Literal["NOT_REQUIRED", "CONFIRMED", "UNKNOWN", "UNMET"]
    evidence: str = Field(min_length=5, max_length=90)


class FeasibilityEvidence(BaseModel):
    eligibility: EligibilityEvidence
    technology: TechnologyEvidence
    experience: ExperienceEvidence
    staffing: StaffingEvidence
    prerequisites: PrerequisiteEvidence


class PreferenceMatch(BaseModel):
    selected: str = Field(max_length=60)
    quote: str = Field(max_length=180)
    status: Literal["DIRECT", "RELATED", "NONE"]


class WorkMatch(PreferenceMatch):
    focus: str = Field(max_length=45)


class RoleMatch(WorkMatch):
    status: Literal["DIRECT", "UNKNOWN", "NONE"]


class UrgencyEvidence(BaseModel):
    score: int = Field(ge=0, le=100)
    reason: str = Field(min_length=10, max_length=500)


class ActionDate(BaseModel):
    step: Literal["APPLICATION", "SURVEY", "APPEAL", "PRELIMINARY", "APPROVAL", "EDIT"]
    quote: str = Field(min_length=4, max_length=150)


class NoticeFacts(BaseModel):
    """Static facts only. Never store company readiness or days remaining here."""

    action: Literal["APPLICATION", "SURVEY", "APPEAL", "PRELIMINARY", "ROLLING", "NONE", "UNKNOWN"]
    dates: list[ActionDate] = Field(max_length=6)
    task_scope: Literal["WORK", "TOPIC", "QUALIFICATION", "BACKGROUND", "OTHER", "NONE"]
    benefit_for: Literal["APPLICANT", "OPERATOR", "OTHER", "NONE"]
    outcome_for: Literal["APPLICANT", "OTHER", "NONE"]
    partnership: Literal["REQUIRED", "OPTIONAL", "NOT_STATED", "UNKNOWN"]
    partner_quote: str = Field(max_length=140)
    preparation: Literal["REQUIRED", "NONE", "UNKNOWN"]
    preparation_quote: str = Field(max_length=140)


class PreferenceJudgments(BaseModel):
    notice: NoticeFacts | None = None
    industry: PreferenceMatch
    task: WorkMatch
    role: RoleMatch
    business_type: WorkMatch
    goal: WorkMatch
    promotion_only: bool


class ScoringEvidence(PreferenceJudgments):
    key: str = Field(pattern=r"^[0-9a-f]{64}$")
    technology: TechnologyEvidence
    experience: ExperienceEvidence


class ConfiguredOpportunityAssessment(PreferenceJudgments):
    # Read older runners' responses, but stop asking the model to calculate urgency.
    urgency: SkipJsonSchema[UrgencyEvidence] = Field(
        default_factory=lambda: UrgencyEvidence(
            score=10, reason="공고의 신청 기한은 미확인 상태입니다."
        )
    )
    feasibility: FeasibilityEvidence
