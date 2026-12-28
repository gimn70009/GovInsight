import asyncio
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.domains.submission.schemas import (
    ConditionAddition,
    Document,
    MissingDocument,
    NotesDraft,
    NotesRequest,
    SelectedCondition,
    Source,
)
from app.domains.submission.service import NotesSettings, context, extract_notes

HEADING = "□ 제출서류"
ROW = "2) 발표자료(ppt) 각 13부\n* 원본 1부, 사본 12부 제출"
EXTRA = "3) 운영기관이 있는 경우 현장 배치도 및 관련 자료집 각 2부"
TEXT = f"{HEADING}\n1) 사업신청 공문\n{ROW}\n유의사항\n※ 서명 후 제출\n{EXTRA}\n□ 문의처\n4) 연락망"
DOC = Document(
    id="d0",
    sourceId="s0",
    title="발표자료(ppt) 각 13부",
    excerpt=ROW.splitlines()[0],
    stage=None,
    appliesTo=None,
)


def missing(**overrides):
    return MissingDocument(
        **(
            dict(
                sourceId="s0",
                heading=HEADING,
                quote=EXTRA,
                requirementLevel="CONDITIONAL",
                conditions=[
                    SelectedCondition(
                        quote="운영기관이 있는 경우", text="운영기관이 있는 경우에 제출합니다."
                    )
                ],
            )
            | overrides
        )
    )


def request(text=TEXT, documents=None):
    return NotesRequest(
        sources=[Source(id="s0", text=text)], documents=documents or [], incomplete=False
    )


def extract(req, rows, additions=None):
    runner = AsyncMock()
    runner.ainvoke.return_value = NotesDraft(
        notes=[], missingDocuments=rows, conditionAdditions=additions or [], complete=True
    )
    result = asyncio.run(extract_notes(req, runner=runner, settings=NotesSettings()))
    runner.ainvoke.assert_awaited_once()
    return result


def test_review_only_reports_missing_rows_and_local_footnotes():
    note = SelectedCondition(
        quote="원본 1부, 사본 12부 제출", text="원본 1부, 사본 12부를 제출합니다."
    )
    addition = ConditionAddition(documentId="d0", quote=ROW, conditions=[note])
    out = extract(request(documents=[DOC]), [missing()], [addition])
    assert out.status == "READY" and not out.notes
    assert out.missingDocuments == [missing()]
    assert out.conditionAdditions == [addition]


def test_separate_number_in_previous_excerpt_is_still_reviewed():
    doc = DOC.model_copy(update={"excerpt": ROW + "\n" + EXTRA})
    out = extract(request(HEADING + "\n" + doc.excerpt, [doc]), [missing()])
    assert out.missingDocuments == [missing()]


def test_table_review_preserves_entire_row_with_tabs():
    row = "3\t시범운영 기록집\t해당 시"
    body = f"{HEADING}\n[표]\n번호\t서류명\t필수여부\n{row}\n[/표]"
    candidate = missing(quote=row, conditions=[])
    out = extract(request(body), [candidate, missing(quote="시범운영 기록집", conditions=[])])
    assert out.missingDocuments == [candidate]


def test_complete_catalog_does_not_need_to_be_echoed():
    out = extract(request(HEADING + "\n" + ROW, [DOC]), [])
    assert out.status == "READY"
    assert out.missingDocuments == [] and out.conditionAdditions == []


def test_no_field_for_generated_titles_or_edits_to_existing_documents():
    with pytest.raises(ValidationError):
        missing(title="현장 배치도")
    with pytest.raises(ValidationError):
        ConditionAddition(
            documentId="d0",
            quote=ROW,
            requirementLevel="OPTIONAL",
            conditions=[SelectedCondition(quote="원본 1부", text="원본 1부를 제출합니다.")],
        )
    with pytest.raises(ValidationError):
        NotesDraft(notes=[], complete=True, selections=[])


def test_unverified_or_duplicate_proposals_are_rejected():
    invalid = [
        missing(quote="3) 원문에 없는 자료집"),
        missing(sourceId="wrong"),
        missing(heading="신청서류"),
        missing(quote="4) 연락망"),
        missing(quote="현장 배치도"),
        missing(quote=EXTRA.removesuffix(" 각 2부")),
        missing(quote=ROW, conditions=[]),
    ]
    out = extract(request(documents=[DOC]), [*invalid, missing(), missing()])
    assert out.status == "PARTIAL"
    assert out.missingDocuments == [missing()]


def test_wrong_document_or_changed_copy_counts_are_rejected():
    bad_conditions = [
        SelectedCondition(
            quote="원본 1부, 사본 12부 제출", text="원본 1부, 사본 13부를 제출합니다."
        ),
        SelectedCondition(
            quote="원본 1부, 사본 12부 제출", text="원본 12부, 사본 1부를 제출합니다."
        ),
        SelectedCondition(quote="운영기관이 있는 경우", text="운영기관이 있는 경우에 제출합니다."),
    ]
    addition = ConditionAddition(documentId="d0", quote=ROW, conditions=bad_conditions)
    out = extract(
        request(documents=[DOC]),
        [],
        [addition, addition.model_copy(update={"documentId": "wrong"})],
    )
    assert out.status == "PARTIAL" and not out.conditionAdditions


def test_failed_review_does_not_invent_an_uncovered_number():
    out = extract(request(documents=[DOC]), [])
    assert out.status == "PARTIAL" and not out.missingDocuments


def test_augmented_catalog_handles_gaps_between_only_the_missing_numbers():
    first = missing(quote="1) 사업신청 공문", requirementLevel="MANDATORY", conditions=[])
    out = extract(request(documents=[DOC]), [first, missing()])
    assert out.status == "READY" and len(out.missingDocuments) == 2


def test_long_document_preserves_whole_list_across_blanks_and_notices():
    section = TEXT.replace("\n", "\n\n")
    req = request(("사업 개요\n사업 소개 자료입니다.\n\n" * 2300) + section)
    shown, truncated = context(req)
    assert truncated and len(shown.sources[0].text) <= 32000
    assert section.split("□ 문의처")[0].strip() in shown.sources[0].text
