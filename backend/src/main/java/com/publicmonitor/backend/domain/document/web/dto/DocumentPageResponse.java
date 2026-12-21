package com.publicmonitor.backend.domain.document.web.dto;

import com.publicmonitor.backend.domain.analysis.entity.OpportunityPriority;
import java.util.List;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;

public record DocumentPageResponse(
        List<DocumentDetectionSummaryResponse> content,
        int page, int size, long totalElements, int totalPages, boolean first, boolean last,
        DocumentPriorityCounts priorityCounts
) {
    public static DocumentPageResponse from(
            List<DocumentDetectionSummaryResponse> content, Pageable pageable,
            OpportunityPriority priority, DocumentPriorityCounts counts
    ) {
        var page = new PageImpl<>(content, pageable, counts.totalFor(priority));
        return new DocumentPageResponse(page.getContent(), page.getNumber(), page.getSize(),
                page.getTotalElements(), page.getTotalPages(), page.isFirst(), page.isLast(), counts);
    }
}
