package com.publicmonitor.backend.domain.document.entity;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class DocumentAttachmentTest {
    @Test
    void pageIndexSurvivesOnlyAnIdenticalFileRetry() {
        String pages = "{\"converted\":true,\"pages\":[[\"본문\"]]}";
        var file = DocumentAttachment.create(null, "공고.hwpx", "https://example.org/notice", "hwpx",
                null, 100L, "a".repeat(64)).recordPageTexts(pages);
        file.updateDownloadMetadata(null, 100L, "a".repeat(64), "본문", AttachmentParseStatus.COMPLETED, null);
        assertThat(file.getPageTextsJson()).isEqualTo(pages);
        file.updateDownloadMetadata(null, 100L, "b".repeat(64), "본문", AttachmentParseStatus.COMPLETED, null);
        assertThat(file.getPageTextsJson()).isNull();
    }
}
