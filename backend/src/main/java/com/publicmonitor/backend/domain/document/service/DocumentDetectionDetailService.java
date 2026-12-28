package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.analysis.entity.AnalysisTask;
import com.publicmonitor.backend.domain.analysis.service.OpportunitySettingsMetadata;
import com.publicmonitor.backend.domain.analysis.entity.DocumentAnalysis;
import com.publicmonitor.backend.domain.analysis.repository.AnalysisTaskRepository;
import com.publicmonitor.backend.domain.analysis.repository.DocumentAnalysisRepository;
import com.publicmonitor.backend.domain.analysis.entity.OpportunityDimensionType;
import com.publicmonitor.backend.domain.analysis.service.OpportunityScoreCalculator;
import com.publicmonitor.backend.domain.document.entity.DocumentAnalysisStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentDetection;
import com.publicmonitor.backend.domain.document.entity.DocumentVersion;
import com.publicmonitor.backend.domain.document.exception.DocumentDetectionException;
import com.publicmonitor.backend.domain.document.exception.DocumentDetectionResponseCode;
import com.publicmonitor.backend.domain.document.repository.DocumentAttachmentRepository;
import com.publicmonitor.backend.domain.document.repository.DocumentDetectionRepository;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRun;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRunStatus;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import org.springframework.context.annotation.Lazy;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.ObjectMapper;

@Service
@Lazy
@RequiredArgsConstructor
public class DocumentDetectionDetailService {

    private final DocumentDetectionRepository detectionRepository;
    private final DocumentAnalysisRepository analysisRepository;
    private final AnalysisTaskRepository analysisTaskRepository;
    private final DocumentAttachmentRepository attachmentRepository;
    private final ObjectMapper objectMapper;
    private final DocumentDetailSnapshotReader snapshotReader;

    @Transactional(readOnly = true)
    public DocumentDetectionDetailResponse findById(Long detectionId) {
        return findById(detectionId, true);
    }

    @Transactional(readOnly = true)
    public DocumentDetectionDetailResponse findSummaryById(Long detectionId) {
        return findById(detectionId, false);
    }

    private DocumentDetectionDetailResponse findById(Long detectionId, boolean includeParticipationGuide) {
        DocumentDetection detection = detectionRepository.findById(detectionId)
                .orElseThrow(() -> new DocumentDetectionException(DocumentDetectionResponseCode.NOT_FOUND));
        DocumentVersion version = detection.getDocumentVersion();
        // Read processing state first so a concurrent completion cannot pair old results with a terminal state.
        ProcessingState processing = processingState(detection, version);
        DocumentAnalysis analysis = analysisRepository.findByDocumentVersionId(version.getId()).orElse(null);
        DocumentAnalysisStatus analysisStatus = DocumentAnalysisStatusResolver.resolve(
                analysis != null, processing.runStatus(), processing.taskState());
        boolean analysisPending = analysisStatus != DocumentAnalysisStatus.FAILED
                && DocumentAnalysisStatusResolver.isProcessing(processing.runStatus(), processing.taskState());
        List<DocumentDetectionDetailResponse.Attachment> attachments = attachmentRepository.findMetadataByDocumentVersionId(version.getId()).stream()
                .map(this::toAttachment)
                .toList();

        var analysisResponse = toAnalysis(analysis);
        var saved = snapshotReader.read(version.getId());
        return new DocumentDetectionDetailResponse(
                detection.getId(),
                detection.getMonitoringRunSource().getMonitoringSource().getOrganizationName(),
                detection.getMonitoringRunSource().getMonitoringSource().getBoardName(),
                version.getTitle(),
                version.getPublishedAt(),
                detection.getChangeType(),
                detection.getDocument().getOriginalUrl(),
                detection.getDocument().getLastDetectedAt(),
                analysisResponse,
                analysisPending,
                analysisStatus,
                DocumentAnalysisStatusResolver.action(detection.getAnalysisAction(), analysis != null,
                        detection.getMonitoringRunSource().getMonitoringRun().getId(), processing.runId(),
                        processing.runStatus(), processing.taskState()),
                analysisStatus == DocumentAnalysisStatus.FAILED ? failureReason(version) : null,
                attachments,
                saved.responsibleOrganizations(),
                saved.submissionGuide(),
                includeParticipationGuide ? saved.participationGuide() : null,
                saved.businessType()
        );
    }

    private ProcessingState processingState(DocumentDetection detection, DocumentVersion version) {
        DocumentDetection latestDetection = detectionRepository
                .findTopByDocumentVersionIdOrderByDetectedAtDescIdDesc(version.getId())
                .orElse(detection);
        MonitoringRun run = latestDetection.getMonitoringRunSource().getMonitoringRun();
        if (!MonitoringRunStatus.inProgress().contains(run.getStatus())) {
            return new ProcessingState(run.getId(), run.getStatus(), null);
        }
        return new ProcessingState(run.getId(), run.getStatus(), analysisTaskRepository.findByRunId(run.getId())
                .map(AnalysisTask::getState).orElse(null));
    }

    private record ProcessingState(Long runId, MonitoringRunStatus runStatus, AnalysisTask.State taskState) {}

    private String failureReason(DocumentVersion version) {
        boolean hasText = version.getContentText() != null && !version.getContentText().isBlank();
        boolean hasAttachmentText = !hasText && attachmentRepository.countReadableByVersionId(version.getId()) > 0;
        return !hasText && !hasAttachmentText
                ? "본문·첨부파일에서 읽을 텍스트를 찾지 못했어요. 이미지로 된 공고일 수 있으니 원문을 확인해 주세요."
                : "분석을 완료하지 못했어요. 원문을 확인하거나 다시 모니터링해 주세요.";
    }

    private DocumentDetectionDetailResponse.Analysis toAnalysis(DocumentAnalysis analysis) {
        if (analysis == null) {
            return null;
        }
        return new DocumentDetectionDetailResponse.Analysis(
                analysis.getSummary(),
                parseKeyPoints(analysis.getKeyPoints()),
                analysis.getImportance(),
                analysis.getReason(),
                analysis.getEligibility(),
                analysis.getFavorableOrNot(),
                parseProposal(analysis.getProposalDirection()),
                parseOpportunity(analysis),
                parseApplicationDeadline(analysis.getComparisonSummary()),
                parseBusinessSummary(analysis.getComparisonSummary())
        );
    }

    private DocumentDetectionDetailResponse.BusinessSummary parseBusinessSummary(String comparisonSummary) {
        if (comparisonSummary == null || comparisonSummary.isBlank()) return null;
        try {
            var summary = objectMapper.readTree(comparisonSummary);
            var purpose = summary.path("purpose");
            var supportScale = summary.path("supportScale");
            return new DocumentDetectionDetailResponse.BusinessSummary(
                    purpose.isString() ? purpose.asString().strip() : null,
                    supportScale.isString() ? supportScale.asString().strip() : null
            );
        } catch (RuntimeException exception) {
            return null;
        }
    }

    private String parseApplicationDeadline(String comparisonSummary) {
        if (comparisonSummary == null || comparisonSummary.isBlank()) return null;
        try {
            var value = objectMapper.readTree(comparisonSummary).path("applicationDeadline");
            return value.isString() ? ApplicationDeadlinePresentation.normalize(value.asString().strip()) : null;
        } catch (RuntimeException exception) {
            return null;
        }
    }

    private DocumentDetectionDetailResponse.Proposal parseProposal(String proposalDirection) {
        if (proposalDirection == null || proposalDirection.isBlank()) {
            return new DocumentDetectionDetailResponse.Proposal(List.of());
        }
        String normalized = proposalDirection.strip();
        if (!normalized.startsWith("{")) {
            return new DocumentDetectionDetailResponse.Proposal(List.of(
                    new DocumentDetectionDetailResponse.Section("기존 제안 방향", normalized)
            ));
        }
        DocumentDetectionDetailResponse.Proposal proposal = objectMapper.readValue(
                PreparationCompatibility.normalize(normalized, objectMapper),
                DocumentDetectionDetailResponse.Proposal.class
        );
        return new DocumentDetectionDetailResponse.Proposal(
                proposal.sections() == null ? List.of() : proposal.sections(),
                proposal.documentType() == null ? "REVIEW_REQUIRED" : proposal.documentType(),
                proposal.draftStatus() == null ? "NOT_APPLICABLE" : proposal.draftStatus(),
                proposal.draftReason() == null
                        ? "기존 분석 결과에는 제안서 판정 정보가 없습니다."
                        : proposal.draftReason(),
                proposal.sourceAttachmentNames() == null ? List.of() : proposal.sourceAttachmentNames(),
                proposal.templateSections() == null ? List.of() : proposal.templateSections(),
                proposal.draftSections() == null ? List.of() : proposal.draftSections(),
                proposal.preparation(),
                proposal.preparationSchemaVersion() == null ? 1 : proposal.preparationSchemaVersion(),
                proposal.usesDemoProfile()
        );
    }

    private DocumentDetectionDetailResponse.Opportunity parseOpportunity(DocumentAnalysis analysis) {
        if (analysis.getOpportunityAssessment() == null || analysis.getOpportunityAssessment().isBlank()) {
            return null;
        }
        StoredOpportunity stored = objectMapper.readValue(
                analysis.getOpportunityAssessment(),
                StoredOpportunity.class
        );
        String missedDeadline = OpportunitySettingsMetadata.missedDeadline(
                analysis.getOpportunityAssessment(), analysis.getComparisonSummary(), objectMapper);
        List<DocumentDetectionDetailResponse.OpportunityDimension> dimensions =
                stored.dimensions().stream()
                        .map(item -> toOpportunityDimension(item, missedDeadline))
                        .filter(Objects::nonNull)
                        .toList();
        Map<OpportunityDimensionType, Integer> scores = dimensions.stream()
                .collect(Collectors.toMap(
                        DocumentDetectionDetailResponse.OpportunityDimension::type,
                        DocumentDetectionDetailResponse.OpportunityDimension::score
                ));
        var preset = OpportunitySettingsMetadata.preset(
                objectMapper.readTree(analysis.getOpportunityAssessment()));
        int totalScore = OpportunityScoreCalculator.calculate(scores, preset);
        int companyFitScore = scores.getOrDefault(OpportunityDimensionType.COMPANY_FIT, 0);
        int feasibilityScore = scores.getOrDefault(OpportunityDimensionType.FEASIBILITY, 0);
        int urgencyScore = scores.getOrDefault(OpportunityDimensionType.URGENCY, 0);
        return new DocumentDetectionDetailResponse.Opportunity(
                totalScore,
                OpportunityScoreCalculator.priority(
                        totalScore,
                        companyFitScore,
                        feasibilityScore,
                        urgencyScore
                ),
                dimensions,
                stored.settingsRevision() == null ? 0 : stored.settingsRevision(),
                preset.weights()
        );
    }

    private DocumentDetectionDetailResponse.OpportunityDimension toOpportunityDimension(
            StoredDimension stored, String missedDeadline
    ) {
        try {
            var type = OpportunityDimensionType.valueOf(stored.type());
            String reason = stored.reason();
            if (missedDeadline != null && type == OpportunityDimensionType.URGENCY) {
                reason = missedDeadline + (missedDeadline.endsWith(".") ? " " : ". ")
                        + "기존 긴급도 점수에는 이 기한이 반영되지 않았습니다.";
            } else if (missedDeadline != null && type == OpportunityDimensionType.FEASIBILITY) {
                reason = reason.replaceAll("마감일 또는 최소 준비 기간이 미정이므로 준비 기간의 충족 여부를 확인해야 합니다\\."
                                + "|신청 기한이 불분명해 최소 준비 기간 \\d+일을 보장하기 어렵습니다\\."
                                + "|신청 기한이 정해져야 준비에 쓸 수 있는 기간을 계산할 수 있습니다\\.",
                        "기존 분석에서는 제출 기한을 준비 기간에 반영하지 못했습니다.");
            }
            return new DocumentDetectionDetailResponse.OpportunityDimension(
                    type,
                    stored.score(),
                    reason,
                    stored.breakdown()
            );
        } catch (IllegalArgumentException exception) {
            return null;
        }
    }

    private record StoredOpportunity(List<StoredDimension> dimensions, Long settingsRevision, String preset) {
    }

    private record StoredDimension(String type, Integer score, String reason,
                                   List<DocumentDetectionDetailResponse.ScoreComponent> breakdown) {
    }

    private DocumentDetectionDetailResponse.Attachment toAttachment(DocumentAttachmentRepository.Metadata attachment) {
        return new DocumentDetectionDetailResponse.Attachment(
                attachment.getFileName(),
                attachment.getFileExtension(),
                attachment.getFileSize(),
                attachment.getParseStatus(),
                attachment.getDownloadUrl()
        );
    }

    private List<String> parseKeyPoints(String keyPoints) {
        if (keyPoints == null || keyPoints.isBlank()) {
            return List.of();
        }
        return Arrays.asList(objectMapper.readValue(keyPoints, String[].class));
    }
}
