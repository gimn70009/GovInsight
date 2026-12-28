package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.List;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class SubmissionTableReadingsTest {
    static final String SPLIT = "19\t기업 확인서 1부\t해당 시\t필수\t유효기간 내";
    static final String MERGED = "19\t기업 확인서 1부\t해당 시 필수\t해당 시 필수\t유효기간 내";
    static final String OTHER = "20\t납세증명서 1부\t필수\t필수\t발급일 기준";

    static String table(String rows) {
        return "□ 신청서류\n[표]\n번호\t제출 서류\t제출 여부\t제출 여부\t비고\n번호\t제출 서류\t주관\t참여\t비고\n"
                + rows + "\n[/표]\n";
    }

    static String readings(String visual, String nativeText) {
        return "[PDF 30페이지 시각 판독]\n" + visual + "\n[문서 전체 텍스트 추출]\n" + nativeText;
    }

    private List<SubmissionDocument> resolve(String text) {
        var file = DocumentAttachment.create(null, "공고.hwpx", "https://example.org/notice", "hwpx",
                null, 1L, "hash", text, AttachmentParseStatus.COMPLETED, null);
        return SubmissionDocumentResolver.resolve("", List.of(file), null).documents();
    }

    @Test void prefersTheNativeObligationAndKeepsNativeOrder() {
        var docs = resolve(readings(table(SPLIT + "\n" + OTHER), table(MERGED + "\n" + OTHER)));
        assertThat(docs).extracting(SubmissionDocument::title).containsExactly("기업 확인서 1부", "납세증명서 1부");
        var first = docs.getFirst();
        assertThat(first.appliesTo()).isEqualTo("주관 · 참여");
        assertThat(first.requirementLevel()).isEqualTo("CONDITIONAL");
        assertThat(first.source().excerpt()).isEqualTo(MERGED);
        assertThat(first.conditions()).contains("유효기간 내.");
        assertThat(resolve(readings(table(MERGED), table(SPLIT))).getFirst().appliesTo())
                .isEqualTo("주관 해당시 / 참여 필수");
    }

    @Test void matchesWhenOnlyTheTableHeadersAreAvailable() {
        var text = readings(table(SPLIT), table(MERGED)).replace("□ 신청서류\n", "");
        assertThat(resolve(text)).singleElement().satisfies(row ->
                assertThat(row.source().excerpt()).isEqualTo(MERGED));
    }

    @Test void keepsMissingAndUnreadableOriginals() {
        assertThat(resolve(readings(table(SPLIT + "\n" + OTHER), table(MERGED))))
                .extracting(SubmissionDocument::title).containsExactlyInAnyOrder("기업 확인서 1부", "납세증명서 1부");
        assertThat(resolve(readings(table(SPLIT), table(MERGED.replace("해당 시 필수", "")))))
                .singleElement().satisfies(row -> assertThat(row.source().excerpt()).isEqualTo(SPLIT));
    }

    @Test void neverCollapsesSeparateNumbersTracksOrDifferentConditions() {
        assertThat(resolve(table(MERGED + "\n" + MERGED.replace("19", "20")))).hasSize(2);
        assertThat(resolve(readings("Track 1\n" + table(SPLIT), "Track 2\n" + table(MERGED)))).hasSize(2);
        assertThat(resolve(readings("Track 1\n" + table(MERGED), "Track 2\n" + table(MERGED)))).hasSize(2);
        assertThat(resolve(readings(table(SPLIT), table(MERGED.replace("유효기간 내", "발급 후 3개월"))))).hasSize(2);
        assertThat(resolve(readings(table(SPLIT), table(MERGED.replace("1부", "2부"))))).hasSize(2);
        assertThat(resolve(table(SPLIT) + table(MERGED))).hasSize(2);
    }
}
