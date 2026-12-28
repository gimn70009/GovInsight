package com.publicmonitor.backend.domain.settings.web.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.PositiveOrZero;

public record UpdateAnalysisSettingsRequest(
        @NotNull @PositiveOrZero Long revision,
        @NotNull Boolean reanalysisEnabled
) {
}
