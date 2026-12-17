package com.publicmonitor.backend.domain.document.service;

import static com.publicmonitor.backend.domain.document.client.SubmissionNotesContract.*;
import static org.assertj.core.api.Assertions.assertThat;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionGuide;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;

class SubmissionReviewTest {
    private static final String HEADER = "□ 제출서류";
    private static final String FIRST = "1) 사업신청 공문 1부";
    private static final String SECOND = "2) 발표자료(ppt) 각 13부\n* 원본 1부, 사본 12부 제출";
    private static final String THIRD = "3) 운영기관이 있는 경우 현장 배치도 및 증빙자료집 각 2부";
    private static final String LAST = "4) 서약서";
    private static final String BODY = String.join("\n", HEADER, FIRST, SECOND, THIRD, LAST, "□ 문의처", "5) 연락망");

    private static MissingDocument missing(String quote, String level, SelectedCondition... conditions) {
        return new MissingDocument("s0", HEADER, quote, level, List.of(conditions));
    }

    private static SubmissionGuide project(String body, List<MissingDocument> rows, ConditionAddition... additions) {
        var raw = SubmissionDocumentResolver.resolve(body, List.of(), null);
        return SubmissionNotesProjection.guide(raw, SubmissionNotesProjection.input(body, List.of(), raw),
                new Response(List.of(), "READY", List.of(), rows, List.of(additions)));
    }

    @Test void tableReviewReadsOnlyTheVerifiedNameColumnAndRejectsWrongObligation() {
        String row = "현장 배치 자료집\t해당 시";
        String text = HEADER + "\n[표]\n서류명\t제출여부\n" + row + "\n[/표]";
        var result = project(text, List.of(missing(row, "MANDATORY"), missing(row, "CONDITIONAL")));
        assertThat(result.documents()).singleElement().satisfies(doc -> {
            assertThat(doc.title()).isEqualTo("현장 배치 자료집");
            assertThat(doc.requirementLevel()).isEqualTo("CONDITIONAL");
            assertThat(doc.source().excerpt()).isEqualTo(row);
        });
        assertThat(project(text.replace("서류명", "평가내용"), List.of(missing(row, "CONDITIONAL"))).documents()).isEmpty();
    }

    @Test void emptyReviewIsCompleteAndNeverRemovesParserRows() {
        var guide = project(BODY, List.of());
        assertThat(guide.notesStatus()).isEqualTo("READY");
        assertThat(guide.documents()).isEqualTo(SubmissionDocumentResolver.resolve(BODY, List.of(), null).documents());
        var request = SubmissionNotesProjection.input(BODY, List.of(), guide).request();
        assertThat(request.documents().getFirst().requirementLevel()).isEqualTo("MANDATORY");
    }

    @Test void aWrappedQuantityMustBeIncludedAndASeparateInstructionStaysOutOfTheTitle() {
        String line = "가. 현장 배치도 및 보충자료집";
        String full = line + "\n각 2부\n서명 후 제출";
        var result = project(HEADER + "\n" + full, List.of(missing(line, "MANDATORY"),
                missing(full, "MANDATORY", new SelectedCondition("서명 후 제출", "서명 후 제출합니다."))));
        assertThat(result.notesStatus()).isEqualTo("PARTIAL");
        assertThat(result.documents()).singleElement().satisfies(doc -> {
            assertThat(doc.title()).isEqualTo("현장 배치도 및 보충자료집 각 2부");
            assertThat(doc.conditions()).containsExactly("서명 후 제출합니다.");
        });
    }

    @Test void onlyInsertsMissingRowAndAppendsConditionsWithoutRecreatingCatalog() {
        var result = project(BODY, List.of(missing(THIRD, "CONDITIONAL",
                        new SelectedCondition("운영기관이 있는 경우", "운영기관이 있는 경우에 제출합니다."))),
                new ConditionAddition("d1", SECOND, List.of(
                        new SelectedCondition("원본 1부, 사본 12부 제출", "원본 1부, 사본 12부를 제출합니다."))));
        assertThat(result.notesStatus()).isEqualTo("READY");
        assertThat(result.documents()).extracting(SubmissionDocument::title)
                .containsExactly("사업신청 공문 1부", "발표자료(ppt) 각 13부", THIRD.substring(3), "서약서");
        assertThat(result.documents().get(1).conditions()).containsExactly("원본 1부, 사본 12부를 제출합니다.");
        assertThat(result.documents().get(1).source().excerpt()).contains("사본 12부 제출");
        assertThat(result.documents().get(2).conditions()).containsExactly("운영기관이 있는 경우에 제출합니다.");
        assertThat(result.documents().get(2).requirementLevel()).isEqualTo("CONDITIONAL");
        assertThat(result.documents().get(2).source().excerpt()).isEqualTo(THIRD);
        assertThat(result.notes()).isEmpty();
    }

    @Test void sameNameAtTwoStagesRequiresTheCorrectIdAndPreservesOptionalTiming() {
        String application = "1) 협약서\n※ 서명 후 제출";
        String agreement = "2) 협약서\n※ 30일 이내 제출 가능";
        String body = "신청서류\n" + application + "\n협약 시 제출서류\n" + agreement;
        var condition = new SelectedCondition("30일 이내 제출 가능", "30일 이내에 제출해야 합니다.");
        var wrong = new ConditionAddition("d0", agreement, List.of(condition));
        var correct = new ConditionAddition("d1", agreement, List.of(condition,
                new SelectedCondition("30일 이내 제출 가능", "30일 이내에 제출할 수 있습니다.")));
        var guide = project(body, List.of(), wrong, correct);
        assertThat(guide.notesStatus()).isEqualTo("PARTIAL");
        assertThat(guide.documents().getFirst().conditions()).isEmpty();
        assertThat(guide.documents().getLast().conditions()).containsExactly("30일 이내에 제출할 수 있습니다.");
    }

    @Test void bulletDescriptionCannotBorrowConditionsFromTheNextRowOrAnExample() {
        String body = HEADER + "\n• 현장 배치도\n• 현장 사진\n※ 원본 1부 제출\n□ 작성 예시\n• 별개 자료";
        var guide = project(body, List.of(missing("• 현장 배치도\n• 현장 사진\n※ 원본 1부 제출",
                "MANDATORY", new SelectedCondition("원본 1부 제출", "원본 1부를 제출합니다.")),
                missing("• 별개 자료", "MANDATORY")));
        assertThat(guide.notesStatus()).isEqualTo("PARTIAL");
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly("현장 사진");
    }

    @Test void alteredOrClippedRowsAndSwappedCopiesNeverChangeParserOutput() {
        var result = project(BODY, List.of(
                missing("5) 연락망", "MANDATORY"), missing("3) 가짜 서류", "MANDATORY"),
                missing("현장 배치도", "MANDATORY"), missing(THIRD.replace(" 각 2부", ""), "CONDITIONAL"),
                missing(THIRD, "MANDATORY"), missing(LAST, "MANDATORY"),
                missing("1) 사업신청 공문 2부", "MANDATORY")),
                new ConditionAddition("d1", SECOND, List.of(
                        new SelectedCondition("사본 12부 제출", "사본 1부를 제출합니다."),
                        new SelectedCondition("원본 1부, 사본 12부 제출", "원본 12부, 사본 1부를 제출합니다."),
                        new SelectedCondition("운영기관이 있는 경우", "운영기관이 있는 경우에 제출합니다."))));
        assertThat(result.notesStatus()).isEqualTo("PARTIAL");
        assertThat(result.documents()).isEqualTo(SubmissionDocumentResolver.resolve(BODY, List.of(), null).documents());
    }

    @Test void duplicateProposalCannotReclassifyExistingConditionalRow() {
        String row = "• 운영기관이 있는 경우 단체소개서";
        var result = project(HEADER + "\n" + row, List.of(missing(row, "MANDATORY"), missing(row, "CONDITIONAL")));
        assertThat(result.documents()).singleElement().satisfies(doc -> {
            assertThat(doc.title()).isEqualTo("단체소개서");
            assertThat(doc.requirementLevel()).isEqualTo("CONDITIONAL");
        });
    }

    @Test void missingAttachmentRowsUseRealPageIndexAndRoundTripThroughStorage() {
        String text = "구비서류\n• 현장 배치도";
        var file = DocumentAttachment.create(null, "공고.pdf", "https://example.org/a", "pdf", null, null,
                null, text, AttachmentParseStatus.COMPLETED, null)
                .recordPageTexts("{\"converted\":false,\"pages\":[[\"사업 개요\"],[\"구비서류\",\"• 현장 배치도\"]]}");
        var raw = new SubmissionGuide(List.of(), List.of());
        var input = SubmissionNotesProjection.input(null, List.of(file), raw);
        var row = new MissingDocument("s0", "구비서류", "• 현장 배치도", "MANDATORY", List.of());
        var mapper = new ObjectMapper();
        var response = new Response(List.of(), "READY", List.of(), List.of(row, row), List.of());
        var result = SubmissionNotesProjection.guide(raw, input, mapper.readValue(mapper.writeValueAsString(response), Response.class));
        assertThat(result.documents()).hasSize(1);
        var source = result.documents().getFirst().source();
        assertThat(source.attachmentName()).isEqualTo("공고.pdf");
        assertThat(source.location()).isEqualTo("2쪽");
        assertThat(result.notesStatus()).isEqualTo("PARTIAL");
    }
}
