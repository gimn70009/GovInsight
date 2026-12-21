package com.publicmonitor.backend.domain.settings.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Entity
@Table(name = "analysis_settings")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class AnalysisSettings {
    public static final long ID = 1L;

    @Id
    @Column(name = "settings_id")
    private Long id = ID;

    @Version
    private Long version;

    @Column(name = "reanalysis_enabled", nullable = false)
    private boolean reanalysisEnabled;

    public static AnalysisSettings defaults() {
        return new AnalysisSettings();
    }

    public long revision() {
        return version == null ? 0 : version + 1;
    }

    public void configureReanalysis(boolean enabled) {
        this.reanalysisEnabled = enabled;
    }
}
