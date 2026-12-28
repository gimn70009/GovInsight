package com.publicmonitor.backend.domain.analysis.service;

import static org.assertj.core.api.Assertions.assertThat;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.*;

import com.publicmonitor.backend.domain.analysis.client.PythonProposalPreparationClient;
import com.publicmonitor.backend.domain.analysis.client.dto.PythonAnalysisDocumentRequest;
import com.publicmonitor.backend.domain.analysis.entity.*;
import com.publicmonitor.backend.domain.analysis.repository.*;
import com.publicmonitor.backend.domain.analysis.web.dto.AnalysisResultRequest;
import com.publicmonitor.backend.domain.document.entity.DocumentDetection;
import com.publicmonitor.backend.domain.document.exception.DocumentDetectionException;
import com.publicmonitor.backend.domain.document.repository.DocumentDetailSnapshotRepository;
import com.publicmonitor.backend.domain.settings.service.EvaluationSettingsService;
import java.time.Clock;
import java.time.LocalDateTime;
import java.util.Optional;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import tools.jackson.databind.json.JsonMapper;

class ManualProposalServiceTest {
    @ParameterizedTest
    @CsvSource({"39,false", "40,true", "59,true", "60,false", "100,false"})
    void onlyCompanyFitDeterminesManualRange(int score, boolean expected) {
        var data = new JsonMapper().valueToTree(Map.of("dimensions", List.of(
                Map.of("type", "URGENCY", "score", 50),
                Map.of("type", "COMPANY_FIT", "score", score))));
        assertThat(ManualProposalService.selectable(data)).isEqualTo(expected);
    }

    @ParameterizedTest
    @CsvSource({"false,false", "false,true", "true,false"})
    void usesSavedRevisionAndRejectsLateUpdates(boolean cached, boolean reanalyzed) {
        var detections = mock(AnalysisDocumentDetectionRepository.class);
        var analyses = mock(DocumentAnalysisRepository.class);
        var snapshots = mock(DocumentDetailSnapshotRepository.class);
        var requests = mock(AnalysisJobRequestService.class);
        var settings = mock(EvaluationSettingsService.class);
        var client = mock(PythonProposalPreparationClient.class);
        var tx = new TransactionTemplate(mock(PlatformTransactionManager.class));
        var service = new ManualProposalService(detections, analyses, snapshots, requests, settings,
                client, new JsonMapper(), tx, Clock.systemUTC());
        var detection = mock(DocumentDetection.class, RETURNS_DEEP_STUBS);
        when(detections.findById(1L)).thenReturn(Optional.of(detection));
        when(detection.getDocumentVersion().getId()).thenReturn(3L);
        var saved = mock(DocumentAnalysis.class);
        when(analyses.findByDocumentVersionId(3L)).thenReturn(Optional.of(saved));
        when(saved.getProposalDirection()).thenReturn(cached ? "{\"preparation\":{}}" : "{}");
        if (cached) {
            assertThat(service.generate(1L)).isTrue();
            verifyNoInteractions(client, snapshots);
            return;
        }
        when(saved.getOpportunityAssessment()).thenReturn("""
                {"settingsRevision":7,"dimensions":[{"type":"COMPANY_FIT","score":50}]}
                """);
        when(saved.getKeyPoints()).thenReturn("[]");
        when(saved.getUsedTools()).thenReturn("[]");
        when(saved.getImportance()).thenReturn(DocumentImportance.HIGH);
        when(saved.getEligibility()).thenReturn(AnalysisEligibility.INELIGIBLE);
        when(saved.getFavorableOrNot()).thenReturn(AnalysisFavorability.NOT_APPLICABLE);
        var time = LocalDateTime.of(2026, 12, 1, 10, 0);
        when(saved.getAnalyzedAt()).thenReturn(time);
        var document = mock(PythonAnalysisDocumentRequest.class);
        when(requests.toRequest(detection, null, null)).thenReturn(document);
        when(document.versionId()).thenReturn(3L);
        when(document.documentId()).thenReturn(2L);
        when(analyses.findByDocumentVersionIdForUpdate(3L)).thenReturn(Optional.of(saved));
        when(client.generate(any())).thenAnswer(call -> {
            if (reanalyzed) doReturn(time.plusMinutes(1)).when(saved).getAnalyzedAt();
            return new AnalysisResultRequest.Proposal(List.of());
        });
        if (reanalyzed) {
            assertThatThrownBy(() -> service.generate(1L)).isInstanceOf(DocumentDetectionException.class);
            verify(saved, never()).updateProposal(any(), any(), any());
            verifyNoInteractions(snapshots);
        } else {
            assertThat(service.generate(1L)).isTrue();
            verify(saved).updateProposal(anyString(), eq("[]"), eq(time));
            verify(snapshots).invalidate(eq(3L), any());
        }
        verify(settings).revision(7L);
        verify(client).generate(argThat(request -> request.evaluationSettings().revision() == 7L
                && "INELIGIBLE".equals(request.analysis().path("eligibility").asString())));
    }
}
