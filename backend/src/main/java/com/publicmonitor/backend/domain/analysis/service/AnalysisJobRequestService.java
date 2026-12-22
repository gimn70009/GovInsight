package com.publicmonitor.backend.domain.analysis.service;

import com.publicmonitor.backend.domain.analysis.client.dto.PythonAnalysisAttachmentRequest;
import com.publicmonitor.backend.domain.analysis.client.dto.PythonAnalysisDocumentRequest;
import com.publicmonitor.backend.domain.analysis.client.dto.PythonAnalysisJobRequest;
import com.publicmonitor.backend.domain.analysis.client.dto.PythonPreviousAnalysisRequest;
import com.publicmonitor.backend.domain.analysis.client.dto.PythonPreviousVersionRequest;
import com.publicmonitor.backend.domain.analysis.entity.AnalysisEligibility;
import com.publicmonitor.backend.domain.analysis.entity.DocumentAnalysis;
import com.publicmonitor.backend.domain.analysis.repository.AnalysisDocumentDetectionRepository;
import com.publicmonitor.backend.domain.analysis.repository.AnalysisDocumentVersionRepository;
import com.publicmonitor.backend.domain.analysis.repository.DocumentAnalysisRepository;
import com.publicmonitor.backend.domain.document.entity.AnalysisAction;
import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.entity.DocumentChangeType;
import com.publicmonitor.backend.domain.document.entity.DocumentDetection;
import com.publicmonitor.backend.domain.document.entity.DocumentVersion;
import com.publicmonitor.backend.domain.document.repository.DocumentAttachmentRepository;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
public class AnalysisJobRequestService {

    private final AnalysisDocumentDetectionRepository detectionRepository;
    private final DocumentAttachmentRepository attachmentRepository;
    private final AnalysisDocumentVersionRepository versionRepository;
    private final DocumentAnalysisRepository analysisRepository;
    private final com.publicmonitor.backend.domain.settings.service.EvaluationSettingsService evaluationSettings;
    private final tools.jackson.databind.ObjectMapper objectMapper;

    @Transactional
    public Optional<PythonAnalysisJobRequest> prepare(Long runId) {
        var snapshot = evaluationSettings.currentSnapshot();
        long revision = snapshot == null ? 0 : snapshot.revision();
        List<PythonAnalysisDocumentRequest> documents = new ArrayList<>();
        var versions = new HashSet<Long>();
        for (var detection : detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(runId)) {
            Long versionId = detection.getDocumentVersion().getId();
            if (!versions.add(versionId)) continue;
            var existing = analysisRepository.findByDocumentVersionId(versionId).orElse(null);
            boolean full = existing == null || detection.getChangeType() != DocumentChangeType.UNCHANGED_DOCUMENT
                    || detection.getAnalysisAction() == AnalysisAction.REANALYZING
                    || detection.getMonitoringRunSource().getMonitoringRun().isReanalysisEnabled()
                    || requiresFullAnalysis(existing, revision);
            if (existing != null) detection.planExistingAnalysis(full);
            if (!full && !requiresLegalReview(existing.getComparisonSummary())) continue;
            var evidence = full && existing != null && detection.getChangeType() == DocumentChangeType.UNCHANGED_DOCUMENT
                    ? OpportunitySettingsMetadata.matchingEvidence(existing.getOpportunityAssessment(), revision, objectMapper)
                    : null;
            var request = toRequest(detection, full ? null : existing, evidence);
            if (hasAnalyzableText(request)) {
                documents.add(request);
            } else {
                detection.recordReanalysisFailure();
            }
        }

        return documents.isEmpty()
                ? Optional.empty()
                : Optional.of(new PythonAnalysisJobRequest(runId, documents, null, snapshot));
    }

    // Isolate preparation failures so the caller can commit its retry counter.
    @Transactional(propagation = org.springframework.transaction.annotation.Propagation.REQUIRES_NEW)
    public Optional<PythonAnalysisJobRequest> prepareForRecovery(Long runId) {
        return prepare(runId);
    }

    private boolean requiresFullAnalysis(DocumentAnalysis analysis, long revision) {
        String assessment = analysis.getOpportunityAssessment();
        boolean reviewSavedProfile = revision > 0 && analysis.getEligibility() == AnalysisEligibility.REVIEW_REQUIRED;
        return OpportunitySettingsMetadata.revision(assessment, objectMapper) < revision
                || OpportunitySettingsMetadata.requiresScoringUpgrade(
                        assessment, objectMapper, reviewSavedProfile, analysis.getProposalDirection(),
                        analysis.getComparisonSummary(), analysis.getSummary())
                || analysis.requiresProposalSchemaUpgrade();
    }

    static boolean requiresLegalReview(String summary) {
        return !LegalReviewPolicy.pendingTypes(summary, java.time.Instant.now()).isEmpty();
    }

    private PythonAnalysisDocumentRequest toRequest(DocumentDetection detection, DocumentAnalysis legalReviewTarget,
                                                    tools.jackson.databind.JsonNode evidence) {
        DocumentVersion version = detection.getDocumentVersion();
        boolean legalOnly = legalReviewTarget != null;
        List<PythonAnalysisAttachmentRequest> attachments = attachmentRepository
                .findAllByDocumentVersionId(version.getId()).stream()
                .sorted(java.util.Comparator.comparing(DocumentAttachment::getId))
                .map(this::toAttachmentRequest)
                .toList();

        return new PythonAnalysisDocumentRequest(
                detection.getId(),
                detection.getDocument().getId(),
                version.getId(),
                detection.getChangeType(),
                detection.getMonitoringRunSource().getMonitoringSource().getOrganizationName(),
                detection.getMonitoringRunSource().getMonitoringSource().getBoardName(),
                version.getTitle(),
                version.getContentText(),
                version.getPublishedAt(),
                detection.getDocument().getOriginalUrl(),
                attachments,
                previousVersion(version).orElse(null),
                previousAnalysis(version).orElse(null),
                legalOnly ? "LEGAL_ONLY" : "FULL",
                legalOnly ? LegalReviewPolicy.pendingTypes(legalReviewTarget.getComparisonSummary(), java.time.Instant.now()) : null,
                evidence
        );
    }

    private boolean hasAnalyzableText(PythonAnalysisDocumentRequest document) {
        boolean hasContent = document.contentText() != null && !document.contentText().isBlank();
        boolean hasAttachmentText = document.attachments().stream()
                .map(PythonAnalysisAttachmentRequest::extractedText)
                .anyMatch(text -> text != null && !text.isBlank());
        return hasContent || hasAttachmentText;
    }

    private PythonAnalysisAttachmentRequest toAttachmentRequest(DocumentAttachment attachment) {
        return new PythonAnalysisAttachmentRequest(
                attachment.getId(),
                attachment.getFileName(),
                attachment.getParseStatus() == AttachmentParseStatus.COMPLETED
                        ? attachment.getExtractedText() : null
        );
    }

    private Optional<PythonPreviousVersionRequest> previousVersion(DocumentVersion version) {
        if (version.getVersionNo() <= 1) {
            return Optional.empty();
        }
        return versionRepository
                .findByDocumentIdAndVersionNo(version.getDocument().getId(), version.getVersionNo() - 1)
                .map(previous -> new PythonPreviousVersionRequest(
                        previous.getId(),
                        previous.getTitle(),
                        previous.getContentText(),
                        attachmentRepository.findAllByDocumentVersionId(previous.getId()).stream()
                                .map(this::toAttachmentRequest)
                                .toList()
                ));
    }

    private Optional<PythonPreviousAnalysisRequest> previousAnalysis(DocumentVersion version) {
        if (version.getVersionNo() <= 1) {
            return Optional.empty();
        }
        return versionRepository
                .findByDocumentIdAndVersionNo(version.getDocument().getId(), version.getVersionNo() - 1)
                .flatMap(previous -> analysisRepository.findByDocumentVersionId(previous.getId()))
                .map(analysis -> new PythonPreviousAnalysisRequest(
                        analysis.getSummary(),
                        analysis.getKeyPoints(),
                        analysis.getEligibility() == null ? null : analysis.getEligibility().name(),
                        analysis.getFavorableOrNot() == null ? null : analysis.getFavorableOrNot().name(),
                        analysis.getProposalDirection()
                ));
    }
}
