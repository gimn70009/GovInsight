package com.publicmonitor.backend.domain.document.web.dto;

import jakarta.validation.constraints.*;
import java.util.List;
import java.util.UUID;

public record ProposalRegenerateRequest(@NotNull @Min(1) Long attachmentId, @Min(0) int partIndex,
        @NotNull @Min(0) Long expectedRevision, @NotNull UUID operationId, @Size(max = 2000) String feedback,
        @Size(min = 1, max = 32) List<@NotBlank @Size(max = 180) String> selectedTitles) {
    public ProposalRegenerateRequest(Long attachmentId, int partIndex, Long expectedRevision,
            UUID operationId, String feedback) {
        this(attachmentId, partIndex, expectedRevision, operationId, feedback, null);
    }
    public ProposalWriteRequest source() { return new ProposalWriteRequest(attachmentId, partIndex, selectedTitles, false); }
}
