package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.RequirementSource;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.List;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class PrintedPageNumbersTest {
    @Test
    void keepsPhysicalPageWhenFoliosAreAbsentIsolatedRepeatedOrContradictory() {
        var numbers = new PrintedPageNumbers(List.of(
                List.of("표지"), List.of("본문\n- 1 -\n별첨 3쪽"), List.of("표\n- 2 -"),
                List.of("공고\n- 3 -", "공고\n- 4 -"), List.of("- 1 -\n본문"),
                List.of("본문\n- 2 -"), List.of("다음 장")), false);
        for (int i = 1; i <= 7; i++) assertThat(numbers.display(i + "쪽")).isEqualTo(i + "쪽");
    }

    @Test
    void verifiedHeaderAndFooterNumbersDoNotExtendThroughUnnumberedDividers() {
        var numbers = new PrintedPageNumbers(List.of(
                List.of("표지"), List.of("제출서류\n-27-", "제출서류\n- 27 -"),
                List.of("-\t28\t-\n주의사항"), List.of("사업자 선정방안"), List.of("공고\n- 30 -")), true);
        assertThat(numbers.display("변환본 2쪽 · 표의 3행")).isEqualTo("27쪽 · 표의 3행");
        assertThat(numbers.display("변환본 3쪽")).isEqualTo("28쪽");
        assertThat(numbers.display("변환본 4쪽")).isEqualTo("변환본 4쪽");
        assertThat(numbers.display("변환본 5쪽")).isEqualTo("변환본 5쪽");
        assertThat(numbers.display("2쪽")).isEqualTo("2쪽");
    }

    @Test
    void verifiesStoredPhysicalMatchAndDoesNotRenumberAgainOnRestart() {
        String quote = "기업확인서 1부";
        var file = DocumentAttachment.create(null, "안내.pdf", "https://example.org/file", "pdf", null,
                1L, "hash", quote, AttachmentParseStatus.COMPLETED, null).recordPageTexts("""
                {"converted":false,"pages":[["표지"],["신청\\n-1-"],["본문\\n-2-"],["기업확인서 1부\\n-3-"]]}
                """);
        var index = new AttachmentPageIndex(List.of(file));
        for (String location : List.of("표의 2행", "4쪽 · 표의 2행", "3쪽 · 표의 2행")) {
            var source = new RequirementSource("ATTACHMENT", "안내.pdf", "제출서류 표", location, quote);
            var item = new SubmissionDocument(quote, "", "MANDATORY", null, null, source);
            assertThat(index.locate(item).source().location()).isEqualTo("3쪽 · 표의 2행");
            assertThat(index.locateParticipation(source, List.of(quote)).location()).isEqualTo("3쪽 · 표의 2행");
        }
        var manual = new RequirementSource("ATTACHMENT", "안내.pdf", "제출서류 표", "2쪽", quote);
        assertThat(index.locateParticipation(manual, List.of(quote))).isSameAs(manual);
    }
}
