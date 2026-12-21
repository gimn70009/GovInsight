package com.publicmonitor.backend.domain.settings.repository;

import com.publicmonitor.backend.domain.settings.entity.AnalysisSettings;
import org.springframework.data.jpa.repository.JpaRepository;

public interface AnalysisSettingsRepository extends JpaRepository<AnalysisSettings, Long> {
}
