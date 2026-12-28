package com.publicmonitor.backend.domain.document.web.dto;

import com.publicmonitor.backend.domain.analysis.entity.OpportunityPriority;

public record DocumentPriorityCounts(long all, long high, long normal, long low) {
    public long totalFor(OpportunityPriority priority) {
        return switch (priority) {
            case null -> all;
            case HIGH -> high;
            case NORMAL -> normal;
            case LOW -> low;
        };
    }
}
