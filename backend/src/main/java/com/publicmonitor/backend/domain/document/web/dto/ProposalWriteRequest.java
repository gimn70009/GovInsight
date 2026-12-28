package com.publicmonitor.backend.domain.document.web.dto;

import java.util.List;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

public record ProposalWriteRequest(@NotNull @Min(1) Long attachmentId, @Min(0) int partIndex,
        @Size(min = 1, max = 32) List<@NotBlank @Size(max = 180) String> selectedTitles,
        Boolean forceRefresh) {
    public ProposalWriteRequest {
        forceRefresh = Boolean.TRUE.equals(forceRefresh);
    }
    public ProposalWriteRequest(Long attachmentId, int partIndex) {
        this(attachmentId, partIndex, null, false);
    }
}
