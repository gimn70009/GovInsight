package com.publicmonitor.backend.domain.analysis.service;

import com.publicmonitor.backend.domain.analysis.entity.DocumentAnalysis;
import com.publicmonitor.backend.domain.analysis.entity.AnalysisTask;
import com.publicmonitor.backend.domain.analysis.repository.AnalysisTaskRepository;
import com.publicmonitor.backend.domain.analysis.entity.OpportunityDimensionType;
import com.publicmonitor.backend.domain.analysis.exception.AnalysisResultException;
import com.publicmonitor.backend.domain.analysis.exception.AnalysisResultResponseCode;
import com.publicmonitor.backend.domain.analysis.repository.AnalysisDocumentDetectionRepository;
import com.publicmonitor.backend.domain.analysis.repository.DocumentAnalysisRepository;
import com.publicmonitor.backend.domain.analysis.web.dto.AnalysisResultRequest;
import com.publicmonitor.backend.domain.analysis.web.dto.AnalysisResultResponse;
import com.publicmonitor.backend.domain.analysis.web.dto.ProposalResultRequest;
import com.publicmonitor.backend.domain.analysis.web.dto.ProposalResultResponse;
import com.publicmonitor.backend.domain.document.entity.DocumentDetection;
import com.publicmonitor.backend.domain.document.entity.AnalysisAction;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRun;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRunStatus;
import com.publicmonitor.backend.domain.monitoring.repository.MonitoringRunRepository;
import com.publicmonitor.backend.domain.report.event.ProposalCompletedEvent;
import java.time.Clock;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.Map;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.ObjectMapper;

@Slf4j
@Service
@RequiredArgsConstructor
public class AnalysisResultService {

    private static final ZoneId SERVICE_ZONE = ZoneId.of("Asia/Seoul");

    private final MonitoringRunRepository monitoringRunRepository;
    private final AnalysisDocumentDetectionRepository detectionRepository;
    private final DocumentAnalysisRepository analysisRepository;
    private final ObjectMapper objectMapper;
    private final Clock clock;
    private final ApplicationEventPublisher eventPublisher;
    private final AnalysisTaskRepository tasks;
    private final AnalysisTaskService taskService;
    private final com.publicmonitor.backend.domain.settings.service.EvaluationSettingsService evaluationSettings;

    @Transactional
    public AnalysisResultResponse receive(AnalysisResultRequest request) {
        MonitoringRun run = monitoringRunRepository.findForUpdate(request.runId())
                .orElseThrow(() -> new AnalysisResultException(AnalysisResultResponseCode.RUN_NOT_FOUND));
        var task = tasks.findByRunId(request.runId()).orElse(null);
        if (task != null && !task.matches(request.jobId(), LocalDateTime.now(clock.withZone(SERVICE_ZONE)))) {
            throw new AnalysisResultException(AnalysisResultResponseCode.STALE_ATTEMPT);
        }
        if (task != null && task.getState() == AnalysisTask.State.DONE) {
            return new AnalysisResultResponse(request.runId(), 0, request.results().size(), 0);
        }
        if (run.getStatus() != MonitoringRunStatus.COLLECTED) {
            throw new AnalysisResultException(AnalysisResultResponseCode.INVALID_RUN_STATUS);
        }
        if (task != null && task.getState() == AnalysisTask.State.ANALYZED) {
            return new AnalysisResultResponse(request.runId(), 0, request.results().size(), 0);
        }

        LocalDateTime analyzedAt = LocalDateTime.now(clock.withZone(SERVICE_ZONE));
        int storedCount = 0;
        int duplicateCount = 0;

        for (AnalysisResultRequest.AnalysisResult result : request.results()) {
            DocumentDetection detection = validatedDetection(
                    request.runId(), result.detectionId(), result.documentId(), result.versionId()
            );
            if (detection.getAnalysisAction() == AnalysisAction.REANALYZED
                    || detection.getAnalysisAction() == AnalysisAction.ANALYZED) {
                duplicateCount++;
                continue;
            }
            Map<OpportunityDimensionType, Integer> opportunityScores = result.opportunity().dimensions().stream()
                    .collect(Collectors.toMap(
                            AnalysisResultRequest.OpportunityDimension::type,
                            AnalysisResultRequest.OpportunityDimension::score
                    ));
            long settingsRevision = result.opportunity().settingsRevision();
            int scoringPolicyVersion = result.opportunity().scoringPolicyVersion();
            var settings = evaluationSettings.revision(settingsRevision);
            var preset = settings == null
                    ? com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsData.Preset.FIT
                    : settings.criteria().preset();
            var ranking = OpportunityRankingCalculator.calculate(opportunityScores, preset);
            var assessmentData = objectMapper.valueToTree(Map.of(
                    "dimensions", result.opportunity().dimensions(),
                    "settingsRevision", settingsRevision, "preset", preset.name(),
                    "scoringPolicyVersion", scoringPolicyVersion));
            var evidence = result.opportunity().scoringEvidence();
            if (evidence != null && evidence.isObject()) {
                ((tools.jackson.databind.node.ObjectNode) assessmentData).set("scoringEvidence", evidence);
            }
            String assessment = objectMapper.writeValueAsString(assessmentData);
            var existingAnalysis = analysisRepository.findByDocumentVersionIdForUpdate(result.versionId());
            if (existingAnalysis.isPresent()) {
                DocumentAnalysis existing = existingAnalysis.orElseThrow();
                long previousRevision = OpportunitySettingsMetadata.revision(existing.getOpportunityAssessment(), objectMapper);
                int previousPolicy = OpportunitySettingsMetadata.scoringPolicyVersion(existing.getOpportunityAssessment(), objectMapper);
                if (previousRevision > settingsRevision
                        || (previousRevision == settingsRevision && previousPolicy > scoringPolicyVersion)) {
                    detection.recordReanalysisFailure();
                    duplicateCount++;
                    continue;
                }
                boolean refresh = detection.getAnalysisAction() == AnalysisAction.REANALYZING;
                updateComparisonSummary(existing, result);
                updateSimilarity(existing, result);
                if (!refresh && !existing.requiresProposalSchemaUpgrade() && previousRevision == settingsRevision
                        && previousPolicy == scoringPolicyVersion) {
                    duplicateCount++;
                    continue;
                }
                existing.replaceAnalysis(
                        result.summary().strip(),
                        objectMapper.writeValueAsString(result.keyPoints()),
                        result.importance(),
                        result.reason().strip(),
                        result.eligibility(),
                        result.favorableOrNot(),
                        objectMapper.writeValueAsString(result.proposal()),
                        ranking.score(),
                        ranking.priority(),
                        assessment,
                        objectMapper.writeValueAsString(result.usedTools()),
                        result.modelName().strip(),
                        analyzedAt
                );
                detection.recordAnalysis(true);
                storedCount++;
                continue;
            }
            DocumentAnalysis analysis = DocumentAnalysis.create(
                    detection.getDocumentVersion(),
                    result.summary().strip(),
                    objectMapper.writeValueAsString(result.keyPoints()),
                    result.importance(),
                    result.reason().strip(),
                    result.eligibility(),
                    result.favorableOrNot(),
                    objectMapper.writeValueAsString(result.proposal()),
                    ranking.score(),
                    ranking.priority(),
                    assessment,
                    objectMapper.writeValueAsString(result.usedTools()),
                    result.modelName().strip(),
                    analyzedAt
            );
            updateComparisonSummary(analysis, result);
            updateSimilarity(analysis, result);
            analysisRepository.save(analysis);
            detection.recordAnalysis(false);
            storedCount++;
        }

        for (AnalysisResultRequest.LegalReviewResult result : request.legalResults()) {
            validatedDetection(request.runId(), result.detectionId(), result.documentId(), result.versionId());
            DocumentAnalysis existing = analysisRepository.findByDocumentVersionId(result.versionId())
                    .orElseThrow(() -> new AnalysisResultException(AnalysisResultResponseCode.ANALYSIS_NOT_FOUND));
            mergeLegalReview(existing, result.legalRisks(), request.jobId());
            storedCount++;
        }

        for (AnalysisResultRequest.AnalysisFailure failure : request.failures()) {
            validatedDetection(
                    request.runId(), failure.detectionId(), failure.documentId(), failure.versionId()
            ).recordReanalysisFailure();
        }

        log.info(
                "AI 분석 결과 저장 완료. runId={} jobId={} storedCount={} duplicateCount={} failedCount={}",
                request.runId(), request.jobId(), storedCount, duplicateCount, request.failures().size()
        );
        if (storedCount + duplicateCount == 0) {
            log.warn(
                    "저장된 AI 분석 결과가 없습니다. runId={} jobId={} failedCount={}",
                    request.runId(), request.jobId(), request.failures().size()
            );
        }
        if (task != null) task.analyzed(analyzedAt, taskService.proposalLease(task));
        eventPublisher.publishEvent(new com.publicmonitor.backend.domain.analysis.event.AnalysisStoredEvent(request.runId()));
        return new AnalysisResultResponse(
                request.runId(), storedCount, duplicateCount, request.failures().size()
        );
    }

    @Transactional
    public ProposalResultResponse receiveProposal(ProposalResultRequest request) {
        MonitoringRun run = monitoringRunRepository.findForUpdate(request.runId())
                .orElseThrow(() -> new AnalysisResultException(
                        AnalysisResultResponseCode.RUN_NOT_FOUND
                ));
        var task = tasks.findByRunId(request.runId()).orElse(null);
        if (task != null && !task.matches(request.jobId(), LocalDateTime.now(clock.withZone(SERVICE_ZONE)))) {
            throw new AnalysisResultException(AnalysisResultResponseCode.STALE_ATTEMPT);
        }
        if (task != null && task.getState() == AnalysisTask.State.DONE) {
            return new ProposalResultResponse(request.runId(), 0);
        }
        if (run.getStatus() != MonitoringRunStatus.COLLECTED) {
            throw new AnalysisResultException(AnalysisResultResponseCode.INVALID_RUN_STATUS);
        }
        if (task != null && task.getState() != AnalysisTask.State.ANALYZED) {
            throw new AnalysisResultException(AnalysisResultResponseCode.STALE_ATTEMPT);
        }
        LocalDateTime updatedAt = LocalDateTime.now(clock.withZone(SERVICE_ZONE));
        int updatedCount = 0;
        for (ProposalResultRequest.ProposalUpdate result : request.results()) {
            DocumentDetection detection = validatedDetection(
                    request.runId(), result.detectionId(), result.documentId(), result.versionId()
            );
            if (detection.getAnalysisAction() == AnalysisAction.REANALYSIS_FAILED
                    || detection.getAnalysisAction() == AnalysisAction.REUSED) continue;
            DocumentAnalysis analysis = analysisRepository.findByDocumentVersionId(result.versionId())
                    .orElseThrow(() -> new AnalysisResultException(
                            AnalysisResultResponseCode.ANALYSIS_NOT_FOUND
                    ));
            analysis.updateProposal(
                    objectMapper.writeValueAsString(result.proposal()),
                    objectMapper.writeValueAsString(result.usedTools()),
                    updatedAt
            );
            updatedCount++;
        }
        log.info(
                "사업 제안 결과 갱신 완료. runId={} jobId={} updatedCount={}",
                request.runId(), request.jobId(), updatedCount
        );
        if (!Boolean.TRUE.equals(request.partial())) {
            if (task != null) task.complete();
            eventPublisher.publishEvent(new ProposalCompletedEvent(request.runId()));
        }
        return new ProposalResultResponse(request.runId(), updatedCount);
    }

    private DocumentDetection validatedDetection(
            Long runId,
            Long detectionId,
            Long documentId,
            Long versionId
    ) {
        DocumentDetection detection = detectionRepository.findById(detectionId)
                .orElseThrow(() -> new AnalysisResultException(AnalysisResultResponseCode.DETECTION_NOT_FOUND));
        boolean matches = detection.getMonitoringRunSource().getMonitoringRun().getId().equals(runId)
                && detection.getDocument().getId().equals(documentId)
                && detection.getDocumentVersion().getId().equals(versionId)
                && detection.getDocumentVersion().getDocument().getId().equals(documentId);
        if (!matches) {
            throw new AnalysisResultException(AnalysisResultResponseCode.RESULT_RELATION_MISMATCH);
        }
        return detection;
    }

    private void updateSimilarity(
            DocumentAnalysis analysis,
            AnalysisResultRequest.AnalysisResult result
    ) {
        if (result.similarityProfile() == null
                || result.similarityEmbedding() == null
                || result.similarityEmbedding().isEmpty()
                || result.embeddingModelName() == null) {
            return;
        }
        analysis.updateSimilarity(
                result.similarityProfile().strip(),
                objectMapper.writeValueAsString(result.similarityEmbedding()),
                result.embeddingModelName().strip()
        );
    }

    private void updateComparisonSummary(
            DocumentAnalysis analysis,
            AnalysisResultRequest.AnalysisResult result
    ) {
        if (result.comparisonSummary() == null) return;
        // Preserve the comparison fields and attach versioned review metadata.
        analysis.updateComparisonSummary(objectMapper.writeValueAsString(result.comparisonSummary()));
        mergeLegalReview(analysis, result.comparisonSummary().legalRisks(), null);
    }
    private void mergeLegalReview(DocumentAnalysis analysis,
            java.util.List<AnalysisResultRequest.LegalRiskFinding> findings, java.util.UUID jobId) {
        var root = objectMapper.createObjectNode();
        try {
            if (analysis.getComparisonSummary() != null) {
                var saved = objectMapper.readTree(analysis.getComparisonSummary());
                if (saved.isObject()) root = (tools.jackson.databind.node.ObjectNode) saved;
            }
        } catch (RuntimeException ignored) {
            // Legacy broken comparison JSON must not block a legal-only repair.
        }
        if (jobId != null && jobId.toString().equals(root.path("legalReviewJobId").asText())) return;
        var byType = new java.util.LinkedHashMap<String, tools.jackson.databind.JsonNode>();
        if (root.path("legalRisks").isArray()) for (var finding : root.path("legalRisks")) {
            byType.put(finding.path("type").asText(), finding);
        }
        var incoming = new java.util.HashSet<String>();
        for (var finding : findings) {
            if (!LegalReviewPolicy.TYPES.contains(finding.type()) || !incoming.add(finding.type())
                    || !java.util.Set.of("RESTRICTION_FOUND", "CAUTION", "NOT_FOUND", "DATA_INSUFFICIENT", "ASSESSMENT_INCOMPLETE")
                    .contains(finding.status())) {
                throw new AnalysisResultException(AnalysisResultResponseCode.RESULT_RELATION_MISMATCH);
            }
            byType.put(finding.type(), objectMapper.valueToTree(finding));
        }
        var array = objectMapper.createArrayNode();
        for (String type : LegalReviewPolicy.TYPES) {
            if (byType.containsKey(type)) array.add(byType.get(type));
        }
        int attempts = root.path("legalReviewVersion").asInt(0) == LegalReviewPolicy.VERSION
                ? root.path("legalReviewAttempts").asInt(0) : 0;
        root.set("legalRisks", array);
        if (jobId != null) root.put("legalReviewJobId", jobId.toString());
        root.put("legalReviewVersion", LegalReviewPolicy.VERSION);
        root.put("legalReviewAttempts", attempts + 1);
        root.put("legalReviewedAt", clock.instant().toString());
        analysis.updateComparisonSummary(objectMapper.writeValueAsString(root));
    }

}
