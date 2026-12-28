package com.publicmonitor.backend.domain.analysis.service;

import java.util.Arrays;
import java.util.List;
import tools.jackson.databind.ObjectMapper;

public final class AnalysisKeyPoints {
    private AnalysisKeyPoints() {}

    public static List<String> parse(String keyPoints, ObjectMapper mapper) {
        if (keyPoints == null || keyPoints.isBlank()) {
            return List.of();
        }
        return Arrays.asList(mapper.readValue(keyPoints, String[].class));
    }
}
