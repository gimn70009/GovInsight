package com.publicmonitor.backend.domain.analysis.service;

import com.publicmonitor.backend.domain.analysis.client.PythonProposalPreparationClient;
import com.publicmonitor.backend.domain.analysis.client.dto.PythonProposalPreparationRequest;
import com.publicmonitor.backend.domain.analysis.entity.DocumentAnalysis;
import com.publicmonitor.backend.domain.analysis.repository.AnalysisDocumentDetectionRepository;
import com.publicmonitor.backend.domain.analysis.repository.DocumentAnalysisRepository;
import com.publicmonitor.backend.domain.analysis.web.dto.AnalysisResultRequest;
import com.publicmonitor.backend.domain.document.exception.DocumentDetectionException;
import com.publicmonitor.backend.domain.document.exception.DocumentDetectionResponseCode;
import com.publicmonitor.backend.domain.document.repository.DocumentDetailSnapshotRepository;
import com.publicmonitor.backend.domain.settings.service.EvaluationSettingsService;
import com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsSnapshot;
import java.time.Clock;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.Objects;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

@Service
@org.springframework.context.annotation.Lazy
@RequiredArgsConstructor
public class ManualProposalService {
    private final AnalysisDocumentDetectionRepository detections;
    private final DocumentAnalysisRepository analyses;
    private final DocumentDetailSnapshotRepository snapshots;
    private final AnalysisJobRequestService requests;
    private final EvaluationSettingsService settings;
    private final PythonProposalPreparationClient client;
    private final ObjectMapper mapper;
    private final TransactionTemplate transactions;
    private final Clock clock;
    private final ConcurrentHashMap<Long, CompletableFuture<Boolean>> active = new ConcurrentHashMap<>();

    private record Input(PythonProposalPreparationRequest request, LocalDateTime analyzedAt,
                         String previousProposal) {}

    public boolean generate(Long detectionId) {
        Input input = transactions.execute(status -> prepare(detectionId));
        if (input == null) return true;
        Long version = input.request().document().versionId();
        var future = new CompletableFuture<Boolean>();
        var existing = active.putIfAbsent(version, future);
        if (existing != null) {
            try {
                return existing.join();
            } catch (java.util.concurrent.CompletionException error) {
                if (error.getCause() instanceof RuntimeException cause) throw cause;
                throw error;
            }
        }
        try {
            // Never hold the database transaction or row lock during the model call.
            var proposal = client.generate(input.request());
            transactions.executeWithoutResult(status -> store(version, input, proposal));
            future.complete(true);
            return true;
        } catch (RuntimeException | Error error) {
            future.completeExceptionally(error);
            throw error;
        } finally {
            active.remove(version, future);
        }
    }

    private Input prepare(Long detectionId) {
        var detection = detections.findById(detectionId).orElseThrow(() ->
                new DocumentDetectionException(DocumentDetectionResponseCode.NOT_FOUND));
        var analysis = analyses.findByDocumentVersionId(detection.getDocumentVersion().getId())
                .orElseThrow(ManualProposalService::conflict);
        var raw = analysis.getProposalDirection();
        if (raw == null || !raw.stripLeading().startsWith("{")) throw conflict();
        var proposal = mapper.readTree(raw);
        if (proposal.path("preparation").isObject()) return null;
        if ("GENERATING".equals(proposal.path("draftStatus").asString("")) ||
                analysis.getOpportunityAssessment() == null) throw conflict();
        var opportunity = mapper.readTree(analysis.getOpportunityAssessment());
        if (!selectable(opportunity)) throw conflict();
        long revision = opportunity.path("settingsRevision").asLong(0);
        var document = requests.toRequest(detection, null, null);
        var stored = mapper.createObjectNode();
        stored.put("detectionId", detectionId);
        stored.put("documentId", document.documentId());
        stored.put("versionId", document.versionId());
        stored.put("summary", analysis.getSummary());
        stored.put("importance", analysis.getImportance().name());
        stored.put("reason", analysis.getReason());
        stored.put("eligibility", analysis.getEligibility().name());
        stored.put("favorableOrNot", analysis.getFavorableOrNot().name());
        stored.put("modelName", analysis.getModelName());
        stored.set("keyPoints", mapper.readTree(analysis.getKeyPoints()));
        stored.set("usedTools", mapper.readTree(analysis.getUsedTools()));
        stored.set("proposal", proposal);
        stored.set("opportunity", opportunity);
        if (analysis.getComparisonSummary() != null) {
            var comparison = mapper.readTree(analysis.getComparisonSummary());
            if (comparison.hasNonNull("purpose")) stored.set("comparisonSummary", comparison);
        }
        var request = new PythonProposalPreparationRequest(document, stored,
                new EvaluationSettingsSnapshot(revision, settings.revision(revision)));
        return new Input(request, analysis.getAnalyzedAt(), raw);
    }

    static boolean selectable(JsonNode opportunity) {
        for (var dimension : opportunity.path("dimensions")) {
            if ("COMPANY_FIT".equals(dimension.path("type").asString(""))) {
                int score = dimension.path("score").asInt(-1);
                return score >= 40 && score < 60;
            }
        }
        return false;
    }

    private void store(Long version, Input input, AnalysisResultRequest.Proposal proposal) {
        DocumentAnalysis current = analyses.findByDocumentVersionIdForUpdate(version)
                .orElseThrow(ManualProposalService::conflict);
        if (!Objects.equals(current.getAnalyzedAt(), input.analyzedAt())
                || !Objects.equals(current.getProposalDirection(), input.previousProposal())) throw conflict();
        var now = LocalDateTime.now(clock.withZone(ZoneId.of("Asia/Seoul")));
        current.updateProposal(mapper.writeValueAsString(proposal), current.getUsedTools(), current.getAnalyzedAt());
        snapshots.invalidate(version, now);
    }

    private static DocumentDetectionException conflict() {
        return new DocumentDetectionException(DocumentDetectionResponseCode.PROPOSAL_PREPARATION_CONFLICT);
    }
}
