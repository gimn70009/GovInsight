package com.publicmonitor.backend.domain.settings.service;

import com.publicmonitor.backend.domain.settings.entity.AnalysisSettings;
import com.publicmonitor.backend.domain.settings.exception.EvaluationSettingsException;
import com.publicmonitor.backend.domain.settings.exception.EvaluationSettingsResponseCode;
import com.publicmonitor.backend.domain.settings.repository.AnalysisSettingsRepository;
import com.publicmonitor.backend.domain.settings.web.dto.AnalysisSettingsResponse;
import com.publicmonitor.backend.domain.settings.web.dto.UpdateAnalysisSettingsRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.orm.ObjectOptimisticLockingFailureException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
public class AnalysisSettingsService {
    private final AnalysisSettingsRepository repository;

    @Transactional(readOnly = true)
    public AnalysisSettingsResponse find() {
        var settings = current();
        return new AnalysisSettingsResponse(settings.revision(), settings.isReanalysisEnabled());
    }

    @Transactional
    public AnalysisSettingsResponse update(UpdateAnalysisSettingsRequest request) {
        var settings = current();
        if (settings.revision() != request.revision()) {
            throw new EvaluationSettingsException(EvaluationSettingsResponseCode.CHANGED);
        }
        if (settings.isReanalysisEnabled() != request.reanalysisEnabled()) {
            settings.configureReanalysis(request.reanalysisEnabled());
            try {
                settings = repository.saveAndFlush(settings);
            } catch (ObjectOptimisticLockingFailureException | DataIntegrityViolationException conflict) {
                throw new EvaluationSettingsException(EvaluationSettingsResponseCode.CHANGED);
            }
        }
        return new AnalysisSettingsResponse(settings.revision(), settings.isReanalysisEnabled());
    }

    private AnalysisSettings current() {
        return repository.findById(AnalysisSettings.ID).orElseGet(AnalysisSettings::defaults);
    }
}
