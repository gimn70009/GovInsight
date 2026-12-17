package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.RequirementSource;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.List;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class AttachmentPageIndexTest {
    private static final String QUOTE = "박사학위를 취득한 지 7년 이내";
    private static final String SECOND = "팀 대표는 신진연구자";
    private static final String SECTION = "주요 내용\n" + SECOND + "\n" + QUOTE;

    @Test
    void qualificationUsesOnlySupportingTextInsideTheSourceAndPreservesLocation() {
        var file = attachment("공고.hwpx", """
                {"converted":true,"pages":[["표지"],[""],["박사학위를 취득한 지 7년 이내","박사학위를취득한지7년이내"]]}
                """);
        var source = new RequirementSource("ATTACHMENT", "공고.hwpx", "주요 내용", "표의 2행", SECTION);
        var scopes = ParticipationRawSources.collectWithScopes(null, List.of(file)).scopes();
        var result = scopes.locatePages(List.of(source), List.of(QUOTE, "다른 파일에 있는 문장입니다.")).getFirst();
        assertThat(result.location()).isEqualTo("변환본 3쪽 · 표의 2행");
        assertThat(result.excerpt()).isEqualTo(SECTION);
        assertThat(source.location()).isEqualTo("표의 2행");
    }

    @Test
    void nativePagePreservesExistingNumbersAndSkipsAmbiguousSources() {
        var file = attachment("공고.pdf", """
                {"converted":false,"pages":[["팀 대표는 신진연구자"],["박사학위를 취득한 지 7년 이내"],["팀 대표는 신진연구자"]]}
                """);
        var pages = new AttachmentPageIndex(List.of(file));
        var source = new RequirementSource("ATTACHMENT", "공고.pdf", "주요 내용", null, SECTION);
        assertThat(pages.locateParticipation(source, List.of(QUOTE)).location()).isEqualTo("2쪽");
        assertThat(pages.locateParticipation(source, List.of(SECOND))).isSameAs(source);
        assertThat(pages.locateParticipation(source, List.of(QUOTE, SECOND))).isSameAs(source);
        assertThat(pages.locateParticipation(source, List.of("7년 이내"))).isSameAs(source);
        assertThat(new AttachmentPageIndex(List.of(file, file)).locateParticipation(source, List.of(QUOTE))).isSameAs(source);
        var numbered = new RequirementSource("ATTACHMENT", "공고.pdf", "주요 내용", "5쪽", QUOTE);
        assertThat(pages.locateParticipation(numbered, List.of())).isSameAs(numbered);
        var body = new RequirementSource("NOTICE_BODY", null, "주요 내용", null, QUOTE);
        assertThat(pages.locateParticipation(body, List.of(QUOTE))).isSameAs(body);
    }

    @Test
    void ignoresTableDelimitersAddedByExtractionWhenComparingRenderedPages() {
        var file = attachment("공고.hwpx", """
                {"converted":true,"pages":[["표지"],["신청 자격 제조기반 중소기업"]]}
                """);
        var pages = new AttachmentPageIndex(List.of(file));
        var source = new RequirementSource("ATTACHMENT", "공고.hwpx", "□ 자격", null,
                "신청 자격\n[표]\n제조기반 중소기업\n[/표]");
        assertThat(pages.locateParticipation(source, List.of("제조기반 중소기업")).location()).isEqualTo("변환본 2쪽");
    }

    @Test
    void sameNameUsesOnlyTheFileContainingTheExactSectionAndItsOwnPages() {
        var first = attachment("공고.hwpx", """
                {"converted":true,"pages":[["박사학위를 취득한 지 7년 이내"]]}
                """);
        String other = "□ (참가 대상) 트랙 구분 없이\no (대표 요건) 팀 대표는 신진연구자";
        var second = DocumentAttachment.create(null, "공고.hwpx", "https://example.org/notice?fileOrd=2",
                "hwpx", null, 10L, "another", other, AttachmentParseStatus.COMPLETED, null).recordPageTexts("""
                {"converted":true,"pages":[["표지"],["팀 대표는 신진연구자"]]}
                """);
        var index = new AttachmentPageIndex(List.of(first, second));
        var source = new RequirementSource("ATTACHMENT", "공고.hwpx", null, null, other);
        var located = index.locateParticipation(source, List.of(SECOND));
        assertThat(located.attachmentUrl()).isEqualTo(second.getDownloadUrl());
        assertThat(located.location()).isEqualTo("변환본 2쪽");
        var initial = index.locateParticipation(new RequirementSource("ATTACHMENT", "공고.hwpx", null, null, SECTION), List.of(QUOTE));
        assertThat(initial.attachmentUrl()).isEqualTo(first.getDownloadUrl());
        assertThat(initial.location()).isEqualTo("변환본 1쪽");
        var ambiguous = new RequirementSource("ATTACHMENT", "공고.hwpx", null, null, SECOND);
        assertThat(index.locateParticipation(ambiguous, List.of(SECOND))).isSameAs(ambiguous);
    }

    @Test
    void submissionUsesItsExactFileEvenWhenSeveralDownloadsShareTheName() {
        String quote = "ㅇ (사전심사 제출물) 연구계획서";
        var other = attachment("대회 공고.hwpx", """
                {"converted":true,"pages":[["연구계획서"]]}
                """);
        var original = DocumentAttachment.create(null, "대회 공고.hwpx", "https://example.org/file?fileOrd=1",
                "hwpx", null, 10L, "original", SECTION + "\n" + quote, AttachmentParseStatus.COMPLETED, null)
                .recordPageTexts("""
                        {"converted":true,"pages":[["표지"],["ㅇ ((사사전전심심사사제제출출물물))연연구구계계획획서서"]]}
                        """);
        var guide = SubmissionDocumentResolver.resolve(null, List.of(other, original), null);
        assertThat(guide.documents()).singleElement().satisfies(item -> {
            assertThat(item.source().attachmentUrl()).isEqualTo(original.getDownloadUrl());
            assertThat(item.source().location()).isEqualTo("변환본 2쪽");
            assertThat(item.source().excerpt()).isEqualTo(quote);
        });
        var shared = new RequirementSource("ATTACHMENT", "대회 공고.hwpx", null, null, SECTION);
        var ambiguous = new SubmissionDocument("신청서", "", "MANDATORY", null, null, shared);
        assertThat(new AttachmentPageIndex(List.of(original, other)).locate(ambiguous)).isSameAs(ambiguous);
    }

    @Test
    void repeatedGlyphLookupKeepsNumbersAndRejectsAmbiguousPages() {
        String quote = "연구계획서 1부(원본)";
        var source = new RequirementSource("ATTACHMENT", "공고.hwpx", null, null, quote);
        var doc = new SubmissionDocument("연구계획서", "", "MANDATORY", null, null, source);
        var file = attachment("공고.hwpx", """
                {"converted":true,"pages":[["연연구구계계획획서서11부(원본)"],["연연구구계계획획서서1부(원본)"]]}
                """);
        assertThat(new AttachmentPageIndex(List.of(file)).locate(doc).source().location()).isEqualTo("변환본 2쪽");
        var repeated = attachment("공고.hwpx", """
                {"converted":true,"pages":[["연연구구계계획획서서1부(원본)"],["연연구구계계획획서서1부(원본)"]]}
                """);
        assertThat(new AttachmentPageIndex(List.of(repeated)).locate(doc).source().location()).isNull();
    }

    @Test
    void prefersAnEquivalentPdfAndLooksUpThePageInThatFileOnly() {
        var editable = export("공고.hwpx", "[PDF 4페이지 시각 판독]\n추가 판독\n[문서 전체 텍스트 추출]\n" + SECTION);
        var pdf = export("공고.PDF", SECTION.replace(" ", "")).recordPageTexts("""
                {"converted":false,"pages":[["주요 내용"],["팀 대표는 신진연구자"],["박사학위를 취득한 지 7년 이내"]]}
                """);
        var pages = new AttachmentPageIndex(List.of(editable, pdf));
        var source = new RequirementSource("ATTACHMENT", "공고.hwpx", "주요 내용", "변환본 4쪽", QUOTE);
        var linked = pages.locateParticipation(source, List.of(QUOTE));
        assertThat(linked.attachmentName()).isEqualTo("공고.hwpx");
        assertThat(linked.location()).isEqualTo("변환본 4쪽");
        assertThat(linked.preferredPdf().fileName()).isEqualTo("공고.PDF");
        assertThat(linked.preferredPdf().downloadUrl()).isEqualTo(pdf.getDownloadUrl());
        assertThat(linked.preferredPdf().location()).isEqualTo("3쪽");
        var submission = new SubmissionDocument("증명서", "", "MANDATORY", null, null, source);
        assertThat(pages.locate(submission).source()).isEqualTo(linked);
    }

    @Test
    void sharedExcerptAloneCannotIdentifyAnEquivalentPdf() {
        var editable = export("공고.hwp", SECTION);
        var source = new RequirementSource("ATTACHMENT", "공고.hwp", "주요 내용", "변환본 4쪽", QUOTE);
        for (var alternative : List.of(export("공고.pdf", SECTION + " 변경"), export("다른 공고.pdf", SECTION),
                export("공고.pdf", ""), export("공고.pdf", SECTION.replace("팀 대표", "팀원")))) {
            assertThat(new AttachmentPageIndex(List.of(editable, alternative))
                    .locateParticipation(source, List.of(QUOTE))).isSameAs(source);
        }
        var pdf = export("공고.pdf", SECTION);
        assertThat(new AttachmentPageIndex(List.of(editable, pdf, pdf))
                .locateParticipation(source, List.of(QUOTE))).isSameAs(source);
        var link = new AttachmentPageIndex(List.of(editable, pdf)).locateParticipation(source, List.of(QUOTE));
        assertThat(link.preferredPdf().location()).isNull();
    }

    private DocumentAttachment export(String name, String text) {
        return DocumentAttachment.create(null, name, "https://example.org/" + name, name.substring(name.lastIndexOf('.') + 1),
                null, 1L, "hash", text, AttachmentParseStatus.COMPLETED, null);
    }

    private DocumentAttachment attachment(String name, String json) {
        return DocumentAttachment.create(null, name, "https://example.org/notice", name.substring(name.lastIndexOf('.') + 1),
                null, 1L, "hash", SECTION, AttachmentParseStatus.COMPLETED, null).recordPageTexts(json);
    }
}
