"""Template inspection and proposal writing contracts, including per-section schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from app.core.schemas import CamelCaseModel
from app.domains.analysis.context.evaluation_settings import EvaluationSettingsSnapshot

MAX_TEMPLATE_CHARS = 80_000

MAX_FIELDS = 32


class TemplateSection(CamelCaseModel):
    title: str = Field(min_length=2, max_length=180)
    source_quote: str = Field(min_length=2, max_length=1000)
    selection_reason: str = Field(min_length=5, max_length=240)


class TemplateInspectRequest(CamelCaseModel):
    force_refresh: bool = False
    file_hash: str = Field(default="", max_length=64)
    file_name: str = Field(min_length=1, max_length=1000)
    template_text: str = Field(min_length=1, max_length=MAX_TEMPLATE_CHARS)


class TemplateInspectResponse(CamelCaseModel):
    status: Literal["WRITABLE", "NOT_WRITABLE", "UNAVAILABLE"]
    verified_sections: list[TemplateSection] = Field(default_factory=list)
    supplement: str = ""
    section_titles: list[str] = Field(default_factory=list)
    message: str = ""


class PreviousDraftSection(CamelCaseModel):
    title: str = Field(min_length=1, max_length=180)
    body: str = Field(min_length=1, max_length=2600)
    source_quote: str = Field(min_length=2, max_length=1000)
    selection_reason: str = Field(min_length=5, max_length=240)


class ProposalWriteRequest(CamelCaseModel):
    evaluation_settings: EvaluationSettingsSnapshot | None = None
    title: str = Field(min_length=1, max_length=500)
    notice_text: str = Field(max_length=16_000)
    file_name: str = Field(min_length=1, max_length=1000)
    template_text: str = Field(min_length=1, max_length=MAX_TEMPLATE_CHARS)
    generation_id: str = Field(default="", max_length=128)
    feedback: str = Field(default="", max_length=2000)
    previous_sections: list[PreviousDraftSection] = Field(
        default_factory=list, max_length=MAX_FIELDS
    )
    selected_titles: list[str] | None = Field(default=None, min_length=1, max_length=MAX_FIELDS)
    verified_sections: list[TemplateSection] = Field(default_factory=list, max_length=MAX_FIELDS)


class TemplateOutline(BaseModel):
    is_writing_template: bool
    sections: list[TemplateSection] = Field(max_length=MAX_FIELDS)


class TemplateLineSelection(BaseModel):
    heading_line_ids: list[int] = Field(min_length=1, max_length=3)
    selection_reason: str = Field(min_length=5, max_length=240)


class TemplateSelectionOutput(BaseModel):
    is_writing_template: bool
    sections: list[TemplateLineSelection] = Field(max_length=MAX_FIELDS)


class WrittenSection(BaseModel):
    section_id: int = Field(ge=1, le=4)
    body: str = Field(min_length=400, max_length=2600)
    company_evidence_ids: list[int] = Field(min_length=1, max_length=6)
    confirmation_items: list[str] = Field(max_length=6)


class WrittenProposal(BaseModel):
    sections: list[WrittenSection] = Field(min_length=1, max_length=4)


class GeneratedSection(WrittenSection):
    # Keep a parsed answer when only prose length is invalid, so repair can see it.
    # WrittenProposal and verify_writing still enforce all publication constraints.
    body: str = Field(description="제출용 본문 400~2,600자. 보통 500~900자를 권장합니다.")


class GeneratedProposal(BaseModel):
    sections: list[GeneratedSection] = Field(min_length=1, max_length=4)


class GeneratedSectionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(description="제출용 본문 400~2,600자. 보통 500~900자를 권장합니다.")
    company_evidence_ids: list[int] = Field(min_length=1, max_length=6)
    confirmation_items: list[str] = Field(max_length=6)


class SectionedProposal(BaseModel):
    """Required named slots bind each body to an already verified template section."""

    model_config = ConfigDict(extra="forbid")

    def as_proposal(self) -> dict:
        return {"sections": [
            {"section_id": int(name.removeprefix("section_")), **getattr(self, name).model_dump()}
            for name in type(self).model_fields
        ]}


def writing_schema(section_ids):
    ids = sorted(section_ids)
    return create_model(
        "ProposalSections_" + "_".join(map(str, ids)),
        __base__=SectionedProposal,
        **{
            f"section_{index}": (GeneratedSectionBody, Field(
                description=f"입력 sections의 section_id={index}에 해당하는 본문입니다."
            ))
            for index in ids
        },
    )


class ProposalWrittenSection(CamelCaseModel):
    title: str
    body: str
    source_quote: str
    selection_reason: str
    company_evidence: list[str]
    confirmation_items: list[str]


class ProposalWriteResponse(CamelCaseModel):
    status: Literal["COMPLETED", "NEEDS_TEMPLATE", "UNAVAILABLE"]
    file_name: str = ""
    uses_demo_profile: bool = False
    sections: list[ProposalWrittenSection] = Field(default_factory=list)
    message: str = ""
