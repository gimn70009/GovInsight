from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

CriterionCode = Literal[
    "BUSINESS_FORM",
    "COMPANY_SIZE",
    "BUSINESS_AGE",
    "LOCATION",
    "LEGAL_FORM",
    "REPRESENTATIVE",
    "REVENUE",
    "CAPITAL",
    "CREDIT",
    "INVESTMENT",
    "EXPORT",
    "IP",
    "CERTIFICATION",
    "TRL",
    "QUALITY",
    "TCB",
    "SECTOR",
    "PRODUCT",
    "EXPERIENCE",
    "BUSINESS_ITEM",
    "HEADCOUNT",
    "EXPERTS",
    "EMPLOYMENT",
    "DUPLICATE",
    "COMPLETION",
    "CLOSURE",
    "TAX",
    "DEFAULT",
    "SANCTIONS",
    "EXCLUDED_SECTOR",
    "PLAN",
    "MATCHING",
    "CONSORTIUM",
    "LINKAGE",
    "PREF_REGION",
    "PREF_SOCIAL",
    "PREF_REPRESENTATIVE",
    "PREF_INVESTMENT_EXPORT",
    "PREF_AWARDS",
    "PREF_CLUSTER",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Criterion(StrictModel):
    code: str
    label: str
    category: str


class ScopeRegion(StrictModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    scope: str = Field(min_length=1, max_length=100)


class Source(StrictModel):
    id: str
    excerpt: str
    group_label: str = ""
    criteria: list[str] = Field(default_factory=list)
    scope_regions: list[ScopeRegion] = Field(default_factory=list)


class ProgramContext(StrictModel):
    source_ids: list[str]
    lines: list[str]


class RewriteRequest(StrictModel):
    # Attachment candidates are not model input. focused.select_sources enforces
    # the source, byte and token budgets after deduplication and local selection.
    sources: list[Source]
    criteria: list[Criterion] = Field(min_length=1, max_length=40)
    business_types: list[str] = Field(default_factory=list, max_length=40)
    program_context: list[ProgramContext] = Field(default_factory=list)


class PreparedRow(StrictModel):
    source_id: str
    raw_excerpt: str
    text: str
    group_label: str
    headers: list[str]
    cells: list[str]
    structure: Literal["text", "table_row", "ambiguous_table"]
    criteria: list[Criterion]


class ConditionDetail(StrictModel):
    review_required: bool = False
    source_ids: list[str] = Field(min_length=1, max_length=4)
    text: str = Field(min_length=1, max_length=240)
    supporting_quotes: list[Annotated[str, Field(min_length=1, max_length=600)]] = Field(
        min_length=1, max_length=4
    )


class Statement(StrictModel):
    review_required: bool = False
    source_ids: list[str]
    criterion: CriterionCode
    text: str
    group_label: str
    supporting_quotes: list[Annotated[str, Field(max_length=600)]] = Field(max_length=4)
    kind: Literal["ELIGIBILITY", "EXCLUSION", "PREFERENCE", "DEDUCTION", "FUNDING"]
    scope: str | None = Field(default=None, max_length=100)
    audience: str | None = Field(default=None, max_length=100)
    details: list[ConditionDetail] = Field(default_factory=list, max_length=16)


class Draft(StrictModel):
    statements: list[Statement]
    unrecoverable_ids: list[str]
    irrelevant_source_ids: list[str] = Field(default_factory=list)


class Verdict(StrictModel):
    index: int
    approved: bool
    errors: list[
        Literal[
            "out_of_scope",
            "incomplete",
            "wrong_criterion",
            "unsupported_fact",
            "missing_qualification",
            "wrong_group",
            "ambiguous_table",
            "duplicate",
            "unnatural_sentence",
        ]
    ]


class Review(StrictModel):
    verdicts: list[Verdict]
    uncovered_source_ids: list[str]


class RewriteResponse(StrictModel):
    program_scopes_resolved: bool = False
    diagnostics: dict[str, int] = Field(default_factory=dict)
    statements: list[Statement]
    evidence_only_ids: list[str]
    status: Literal["READY", "PARTIAL", "UNAVAILABLE"]
    irrelevant_source_ids: list[str] = Field(default_factory=list)
