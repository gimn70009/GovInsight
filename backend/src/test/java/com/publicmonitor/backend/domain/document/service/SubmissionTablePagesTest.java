package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.RequirementSource;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

import static org.assertj.core.api.Assertions.assertThat;

class SubmissionTablePagesTest {
    private static final String QUOTE = "1\t사업 신청서 1부\t필수\t-\t[서식1] *별첨 3p";
    private static final String TABLE = """
            [표]
            번호\t제출 서류\t제출 여부\t제출 여부\t비고
            번호\t제출 서류\t주관\t참여\t비고
            1\t사업 신청서 1부\t필수\t-\t[서식1] *별첨 3p
            2\t사업계획 요약서 1부\t필수\t-\t[서식2] *별첨 4p
            3\t사용인감계 1부\t해당 시\t해당 시\t[서식3] *별첨 5p
            [/표]
            """;
    private static final String RENDERED = """
            1 사업1 필수 신청서 부 - 서식[1] 별첨* 3p
            2 사업계획1 필수 요약서 부 - 서식[2] 별첨* 4p
            3 사용인감계1 해당 부 시 서식[3] 별첨* 5p
            """;
    private static final DocumentAttachment ORIGINAL = file("안내.hwpx", "1", TABLE, null);

    @Test
    void matchesThePhysicalPageAndDownloadEvenWithLegacyDisplayName() {
        for (String name : List.of("안내.pdf", "안내.hwpx")) {
            var pdf = file(name, "2", RENDERED, pages(false, "표지", RENDERED));
            var result = locate("표의 3행", ORIGINAL, pdf);
            assertThat(result.attachmentName()).isEqualTo("안내.hwpx");
            assertThat(result.excerpt()).isEqualTo(QUOTE);
            assertThat(result.preferredPdf().location()).isEqualTo("2쪽");
            assertThat(result.preferredPdf().fileName()).isEqualTo("안내.pdf");
            assertThat(result.preferredPdf().downloadUrl()).isEqualTo(pdf.getDownloadUrl());
            assertThat(locate("7쪽", ORIGINAL, pdf).preferredPdf()).isNull();
        }
    }

    @Test
    void prefersAnEstablishedLocalPageOverAnInterleavedAlternateExport() {
        var original = file("안내.hwpx", "1", TABLE, pages(true, RENDERED));
        var pdf = file("안내.pdf", "2", RENDERED, pages(false, "표지", RENDERED));
        var result = locate("표의 3행", original, pdf);
        assertThat(result.location()).isEqualTo("변환본 1쪽 · 표의 3행");
        assertThat(result.preferredPdf()).isNull();
    }

    @Test
    void samePrintedPageAcrossDifferentPhysicalPagesAndLegacyLinks() {
        var pdf = file("안내.hwpx", "2", RENDERED, pages(false, "표지", "목차", RENDERED + "- 1 -", "- 2 -\n본문"));
        var result = locate("표의 3행", ORIGINAL, pdf);
        assertThat(result.preferredPdf().location()).isEqualTo("1쪽");
        var hwpx = file("안내.hwpx", "1", TABLE, pages(true, "표지", RENDERED + "- 1 -", "본문\n- 2 -"));
        assertThat(locate("변환본 2쪽 · 표의 3행", hwpx).location()).isEqualTo("1쪽 · 표의 3행");
    }

    @Test
    void rejectsChangedCountsUnrelatedFilesAndAmbiguousPagesOrDownloads() {
        for (var pdf : List.of(
                file("안내.pdf", "2", RENDERED, pages(false, RENDERED.replace("사업1", "사업2"))),
                file("안내.pdf", "2", RENDERED, pages(false, RENDERED.replace("사용인감계", "증명서"))),
                file("안내.pdf", "2", RENDERED, pages(false, RENDERED, RENDERED)),
                file("다른 안내.pdf", "2", RENDERED, pages(false, RENDERED)),
                file("안내.hwpx", "2", RENDERED, pages(true, RENDERED)))) {
            assertThat(locate("표의 3행", ORIGINAL, pdf).preferredPdf()).isNull();
        }
        assertThat(locate(null, ORIGINAL, file("안내.pdf", "2", RENDERED, pages(false, RENDERED)),
                file("안내.pdf", "3", RENDERED, pages(false, RENDERED))).preferredPdf()).isNull();
    }

    private static RequirementSource locate(String location, DocumentAttachment... files) {
        var source = new RequirementSource("ATTACHMENT", "안내.hwpx", "제출서류 표", location, QUOTE);
        var item = new SubmissionDocument("사업 신청서 1부", "", "MANDATORY", null, null, source);
        return new AttachmentPageIndex(List.of(files)).locate(item).source();
    }

    private static String pages(boolean converted, String... texts) {
        var pages = java.util.Arrays.stream(texts).map(List::of).toList();
        return "{\"converted\":" + converted + ",\"pages\":" + JsonMapper.builder().build().writeValueAsString(pages) + "}";
    }

    private static DocumentAttachment file(String name, String id, String text, String pages) {
        return DocumentAttachment.create(null, name, "https://example.org/download?id=" + id,
                name.substring(name.indexOf('.') + 1), null, 10L, id, text, AttachmentParseStatus.COMPLETED, null)
                .recordPageTexts(pages);
    }
}
