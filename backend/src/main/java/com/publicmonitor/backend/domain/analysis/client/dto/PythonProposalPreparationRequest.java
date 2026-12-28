package com.publicmonitor.backend.domain.analysis.client.dto;

import com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsSnapshot;
import tools.jackson.databind.JsonNode;

public record PythonProposalPreparationRequest(
        PythonAnalysisDocumentRequest document,
        JsonNode analysis,
        EvaluationSettingsSnapshot evaluationSettings
) {}
