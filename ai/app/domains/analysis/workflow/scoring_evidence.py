"""Keep repeatable preference judgments separate from time-sensitive checks."""

import hashlib
import json

from pydantic import ValidationError

from app.domains.analysis.schemas.feasibility import (
    ConfiguredOpportunityAssessment,
    PreferenceJudgments,
    ScoringEvidence,
)
from app.domains.analysis.schemas.request import AnalysisChangeType, AnalysisDocumentRequest
from app.domains.analysis.workflow.feasibility_scoring import SCORING_POLICY_VERSION


def _key(document: AnalysisDocumentRequest) -> str:
    # Attachments can become readable without creating a new version.
    settings = document.evaluation_settings
    inputs = [
        SCORING_POLICY_VERSION,
        document.document_id,
        document.version_id,
        document.title,
        document.content_text,
        document.published_at.isoformat() if document.published_at else None,
        sorted(
            (a.file_name, hashlib.sha256((a.extracted_text or "").encode()).hexdigest())
            for a in document.attachments
        ),
        settings.model_dump(mode="json") if settings else None,
    ]
    return hashlib.sha256(
        json.dumps(inputs, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def stabilize_scoring(
    document: AnalysisDocumentRequest, current: ConfiguredOpportunityAssessment
) -> tuple[ConfiguredOpportunityAssessment, ScoringEvidence]:
    key = _key(document)
    if document.change_type == AnalysisChangeType.UNCHANGED_DOCUMENT and document.scoring_evidence:
        try:
            saved = ScoringEvidence.model_validate(document.scoring_evidence, strict=True)
        except ValidationError:
            saved = None
        if saved and saved.key == key:
            # Reapply the normal quote checks, partner rules and caps after this step.
            facts = current.model_copy(
                update={name: getattr(saved, name) for name in PreferenceJudgments.model_fields}
            )
            facts.feasibility = current.feasibility.model_copy(
                update={
                    "technology": saved.technology,
                    "experience": saved.experience,
                }
            )
            return facts, saved

    return current, ScoringEvidence(
        key=key,
        **current.model_dump(include=set(PreferenceJudgments.model_fields)),
        technology=current.feasibility.technology,
        experience=current.feasibility.experience,
    )
