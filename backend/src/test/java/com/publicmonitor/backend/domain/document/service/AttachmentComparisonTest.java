package com.publicmonitor.backend.domain.document.service;

import static org.assertj.core.api.Assertions.assertThat;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.CollectionResultRequest.CollectedAttachment;
import java.util.List;
import org.junit.jupiter.api.Test;

class AttachmentComparisonTest {
    private final DocumentVersionHasher hasher = new DocumentVersionHasher();
    private final CollectedAttachment form = file("계획서.hwpx", "file-1", "a");
    private final CollectedAttachment failed = file("계획서.hwpx", "file-1", null);
    private final CollectedAttachment pdf = file("공고.pdf", "file-2", "b");
    private final String hash = hasher.hash("모집", "본문", List.of(form, pdf));

    @Test
    void missingHashCannotHideAnIndependentChange() {
        assertThat(same("모집", "본문", pdf, failed)).isTrue();
        assertThat(same("수정", "본문", failed, pdf)).isFalse();
        assertThat(same("모집", "수정된 본문", failed, pdf)).isFalse();
        assertThat(same("모집", "본문", failed, file("공고.pdf", "file-2", "c"))).isFalse();
        assertThat(same("모집", "본문", failed)).isFalse();
        assertThat(same("모집", "본문", failed, pdf, file("양식.pdf", "file-3", "c"))).isFalse();
        assertThat(same("모집", "본문", file("새양식.hwpx", "file-1", null), pdf)).isFalse();
        assertThat(same("모집", "본문", file("계획서.hwpx", "file-3", null), pdf)).isFalse();
    }

    private boolean same(String title, String body, CollectedAttachment... files) {
        var before = List.of(form, pdf).stream().map(f -> DocumentAttachment.create(null,
                f.fileName(), f.downloadUrl(), null, null, null, f.fileHash())).toList();
        return new AttachmentComparison(before, List.of(files))
                .matches(hash, title, body, List.of(files), hasher, ignored -> null);
    }

    private static CollectedAttachment file(String name, String url, String hash) {
        return new CollectedAttachment(name, url, null, null, hash == null ? null : hash.repeat(64),
                hash == null ? AttachmentParseStatus.FAILED : AttachmentParseStatus.COMPLETED, null);
    }
}
