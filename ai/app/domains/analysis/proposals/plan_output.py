"""Model-only structure. Keep the API and stored plan compatible with earlier proposals."""

import re
from typing import Annotated

from pydantic import BeforeValidator, Field, ValidationError, field_validator

from app.core.schemas import CamelCaseModel
from app.domains.analysis.schemas.proposal_plan import ProposalPlan


class ProposedUse(CamelCaseModel):
    problem: str = Field(min_length=5, max_length=180)
    approach: str = Field(min_length=5, max_length=180)


class OutcomeCheck(CamelCaseModel):
    comparison: str = Field(min_length=5, max_length=180)
    decision: str = Field(min_length=5, max_length=180)


def _sentence_key(text: str) -> str:
    return re.sub(r"\s+", "", text).rstrip(".!?。")


def complete_sentences(*parts: str, limit: int) -> str | None:
    """Fit whole Korean sentences in the API field, never invent a clipped conclusion."""
    result = ""
    seen = set()
    for part in parts:
        for sentence in re.split(r"(?<=다[.!。])\s+", part.strip()):
            if sentence.endswith(("니다", "시오", "한다", "된다")):
                sentence += "."
            key = _sentence_key(sentence)
            if len(sentence) < 5 or key in seen or not sentence.endswith((".", "!", "。")):
                continue
            candidate = f"{result} {sentence}".strip()
            if len(candidate) <= limit:
                result = candidate
                seen.add(key)
    return result or None


class PlanModelOutput(ProposalPlan):
    @field_validator("steps", "roles", "writing", "actions", mode="wrap")
    @classmethod
    def retain_valid_rows(cls, values, handler):
        try:
            return handler(values)
        except ValidationError as exc:
            # Only isolate row-level failures. Keep the collection limits strict.
            errors = exc.errors(include_input=False)
            if not isinstance(values, list) or not all(
                err["loc"] and isinstance(err["loc"][0], int) for err in errors
            ):
                raise
            invalid = {err["loc"][0] for err in errors}
            return handler([row for index, row in enumerate(values) if index not in invalid])

    @field_validator("goal", mode="before", json_schema_input_type=ProposedUse | None)
    @classmethod
    def describe_use(cls, value):
        if not isinstance(value, dict):
            return complete_sentences(value, limit=240) if isinstance(value, str) else value
        try:
            use = ProposedUse.model_validate(value)
        except ValidationError:
            # Do not discard independent actions and roles for a malformed idea.
            return None
        return complete_sentences(use.problem, use.approach, limit=240)

    @field_validator("outcome", mode="before", json_schema_input_type=OutcomeCheck | None)
    @classmethod
    def describe_outcome(cls, value):
        if not isinstance(value, dict):
            return complete_sentences(value, limit=200) if isinstance(value, str) else value
        try:
            check = OutcomeCheck.model_validate(value)
        except ValidationError:
            return None
        return complete_sentences(check.comparison, check.decision, limit=200)


_DEFERRAL = re.compile(
    r"(?:검토|논의|검토를\s*보류)할지\s*(?:결정|판단|검토|정)합니다\.?$"
    r"|(?:확인|검토|논의)\s*여부를\s*(?:결정|정)합니다\.?$"
)


def _agenda_items(values):
    if not isinstance(values, list):
        return values
    items = []
    seen = set()
    for value in values:
        if not isinstance(value, str):
            continue
        text = value.strip()
        if not text:
            continue
        # Leave submission checks intact for the dedicated review splitter.
        if re.match(r"제출\s*여부\s*확인\s*:", text):
            items.append(text)
            continue
        if len(seen) >= 3:
            continue
        text = re.sub(r"(결정|판단|협의)할(?:까요| 것인가)[?？]$", r"\1합니다.", text)
        text = re.sub(r"할(?:까요| 것인가)[?？]$", "할지 결정합니다.", text)
        if text.endswith(("?", "？")):
            continue
        if text.endswith(("할지", "을지", "를지")):
            text += " 결정합니다."
        if _DEFERRAL.search(text) or not text.endswith(("니다.", "니다")):
            continue
        if text.endswith("니다"):
            text += "."
        if len(text) > 100:
            continue
        key = _sentence_key(text)
        if key and key not in seen:
            items.append(text)
            seen.add(key)
    return items


MeetingAgenda = Annotated[
    list[str],
    BeforeValidator(
        _agenda_items,
        json_schema_input_type=Annotated[
            list[Annotated[str, Field(max_length=100)]], Field(max_length=3),
        ],
    ),
]
