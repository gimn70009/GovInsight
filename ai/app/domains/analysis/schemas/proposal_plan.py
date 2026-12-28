"""Optional recommendations, kept separate from sourced application requirements."""

from typing import Annotated

from pydantic import Field, field_validator

from app.core.schemas import CamelCaseModel

KeyPhrase = Annotated[str, Field(min_length=3, max_length=40)]


class ProposalKeyPhrases(CamelCaseModel):
    """Display-only selections, never evidence or additional proposal text."""

    strategy: list[KeyPhrase] = Field(default_factory=list, max_length=4)
    idea: list[KeyPhrase] = Field(default_factory=list, max_length=5)
    roles: list[KeyPhrase] = Field(default_factory=list, max_length=3)
    materials: list[KeyPhrase] = Field(default_factory=list, max_length=7)
    actions: list[KeyPhrase] = Field(default_factory=list, max_length=5)
    agenda: list[KeyPhrase] = Field(default_factory=list, max_length=3)
    stops: list[KeyPhrase] = Field(default_factory=list, max_length=4)

    @field_validator("*", mode="before")
    @classmethod
    def clean_selections(cls, values, info):
        if not isinstance(values, list):
            return []
        limit = next(
            m.max_length for m in cls.model_fields[info.field_name].metadata
            if hasattr(m, "max_length")
        )
        return list(dict.fromkeys(
            value.strip() for value in values
            if isinstance(value, str) and 3 <= len(value.strip()) <= 40
            and value.strip().isprintable() and any(c.isalnum() for c in value)
        ))[:limit]


class PlanPoint(CamelCaseModel):
    title: str = Field(min_length=1, max_length=60)
    detail: str = Field(min_length=5, max_length=240)


class WritingPoint(PlanPoint):
    evaluation_criterion: str | None = Field(default=None, min_length=2, max_length=150)


class ProposedRole(CamelCaseModel):
    participant: str = Field(min_length=1, max_length=80)
    responsibility: str = Field(min_length=5, max_length=200)
    discussion: str = Field(min_length=2, max_length=150)


class ProposedAction(PlanPoint):
    suggested_owner: str = Field(min_length=1, max_length=60)
    material: str = Field(min_length=2, max_length=120)
    completion_criterion: str | None = Field(default=None, min_length=5, max_length=180)


class ProposalPlan(CamelCaseModel):
    goal: str | None = Field(default=None, min_length=5, max_length=240)
    steps: list[PlanPoint] = Field(default_factory=list, max_length=3)
    outcome: str | None = Field(default=None, min_length=5, max_length=200)
    roles: list[ProposedRole] = Field(default_factory=list, max_length=3)
    writing: list[WritingPoint] = Field(default_factory=list, max_length=3)
    actions: list[ProposedAction] = Field(default_factory=list, max_length=5)
