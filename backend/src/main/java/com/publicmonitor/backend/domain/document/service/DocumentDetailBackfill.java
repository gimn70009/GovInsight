package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.analysis.repository.DocumentAnalysisRepository;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.entity.DocumentVersion;
import com.publicmonitor.backend.domain.document.entity.DocumentDetailSnapshot.State;
import com.publicmonitor.backend.domain.document.repository.DocumentAttachmentRepository;
import com.publicmonitor.backend.domain.document.repository.DocumentDetailSnapshotRepository;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.RequirementSource;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.context.annotation.Lazy;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

/** Supplement unresolved business types and attachment references while preserving old display JSON and its analysis status. */
@Service
@Lazy
@RequiredArgsConstructor
public class DocumentDetailBackfill {
    private final DocumentDetailSnapshotRepository snapshots;
    private final DocumentAttachmentRepository attachments;
    private final DocumentAnalysisRepository analyses;
    private final ObjectMapper mapper;

    @Transactional
    public void supplement(Long id) {
        var snapshot = snapshots.findForUpdate(id).orElse(null);
        if (snapshot == null || snapshot.getState() != State.READY || snapshot.getPayloadJson() == null) return;
        var payload = mapper.readTree(snapshot.getPayloadJson());
        var guide = payload.path("participationGuide");
        var replacements = new HashMap<JsonNode, JsonNode>();
        var entries = new ArrayList<JsonNode>();
        for (var category : guide.path("categories")) {
            for (var row : category.path("rows")) {
                for (var entry : row.path("entries")) {
                    if (needsReference(entry)) entries.add(entry);
                }
            }
        }
        var submissions = new ArrayList<JsonNode>();
        for (var document : payload.path("submissionGuide").path("documents")) {
            var source = document.path("source");
            if ("ATTACHMENT".equals(source.path("origin").asString(""))) submissions.add(document);
        }
        boolean review = "REVIEW_REQUIRED".equals(payload.path("businessType").path("status").asString(""));
        if (entries.isEmpty() && submissions.isEmpty() && !review) return;
        var files = attachments.findAllByDocumentVersionId(id);
        boolean changed = review && recoverType(snapshot.getVersion(), files, (ObjectNode) payload);
        var pages = new AttachmentPageIndex(files);
        for (var document : submissions) {
            var item = mapper.treeToValue(document, SubmissionDocument.class);
            var located = pages.locate(item).source();
            if (!(document.path("source") instanceof ObjectNode source) || item.source().equals(located)) continue;
            if (AttachmentPageIndex.hasPage(located.location()) && (!located.location().equals(item.source().location())
                    || (located.attachmentUrl() != null && !located.attachmentUrl().equals(item.source().attachmentUrl())))) {
                source.put("location", located.location());
                if (located.attachmentUrl() != null) source.put("attachmentUrl", located.attachmentUrl());
                changed = true;
            }
            if (located.preferredPdf() != null && !located.preferredPdf().equals(item.source().preferredPdf())) {
                source.set("preferredPdf", mapper.valueToTree(located.preferredPdf()));
                changed = true;
            }
        }
        if (payload.path("submissionGuide").path("documents") instanceof ArrayNode documents) {
            changed |= reconcileReadings(documents, files);
        }
        for (var entry : entries) {
            var rule = entry.path("rule");
            var original = rule.deepCopy();
            if (locate(entry, pages)) replacements.put(original, rule.path("sources"));
        }
        if (replacements.isEmpty() && !changed) return;
        // The same rule also appears in the flat list, without the entry's supporting quotes.
        for (var rule : guide.path("rules")) {
            var sources = replacements.get(rule);
            if (sources != null && rule instanceof ObjectNode target) target.set("sources", sources);
        }
        snapshot.supplementDisplay(mapper.writeValueAsString(payload));
    }

    private boolean recoverType(DocumentVersion version, List<DocumentAttachment> files, ObjectNode payload) {
        var analysis = analyses.findByDocumentVersionId(version.getId()).orElse(null);
        String proposal = analysis == null ? null : analysis.getProposalDirection();
        String documentType = proposal != null && proposal.stripLeading().startsWith("{")
                ? mapper.readTree(proposal).path("documentType").asString(null) : null;
        var result = BusinessTypeResolver.resolve(version.getTitle(), version.getContentText(), files,
                analysis == null ? null : analysis.getComparisonSummary(), documentType, mapper);
        if (!"CLASSIFIED".equals(result.status())) return false;
        payload.set("businessType", mapper.valueToTree(result));
        return true;
    }

    private boolean reconcileReadings(ArrayNode documents, List<DocumentAttachment> files) {
        boolean changed = false;
        for (var file : files) {
            String name = file.getFileName();
            String text = file.getExtractedText();
            if (text == null || text.length() > SubmissionDocumentResolver.MAX_TEXT || name == null) continue;
            var readings = new SubmissionTableReadings(text, name);
            if (!readings.hasReadings() || files.stream().filter(f -> name.equals(f.getFileName())).count() != 1) continue;
            var indices = new ArrayList<Integer>();
            var saved = new ArrayList<SubmissionDocument>();
            var titles = new HashSet<String>();
            boolean repeated = false;
            for (int i = 0; i < documents.size(); i++) {
                var source = documents.get(i).path("source");
                if (!name.equals(source.path("attachmentName").asString(""))
                        || !"제출서류 표".equals(source.path("sectionTitle").asString(""))) continue;
                var item = mapper.treeToValue(documents.get(i), SubmissionDocument.class);
                indices.add(i);
                saved.add(item);
                if (!titles.add(item.title())) repeated = true;
            }
            if (!repeated) continue;
            var canonical = StructuredSubmissionTable.read(text, name, readings).documents().stream()
                    .filter(item -> "제출서류 표".equals(item.source().sectionTitle())).toList();
            var order = readings.retainedOrder(saved, canonical);
            if (order.isEmpty()) continue;
            var kept = order.stream().map(indices::get).map(documents::get).toList();
            for (int i = 0; i < kept.size(); i++) documents.set(indices.get(i), kept.get(i));
            for (int i = indices.size() - 1; i >= kept.size(); i--) documents.remove(indices.get(i).intValue());
            changed = true;
        }
        return changed;
    }

    private static boolean needsReference(JsonNode entry) {
        if (!"VERIFIED".equals(entry.path("displayStatus").asString(""))) return false;
        for (var source : entry.path("rule").path("sources")) {
            if ("ATTACHMENT".equals(source.path("origin").asString(""))) return true;
        }
        return false;
    }

    private boolean locate(JsonNode entry, AttachmentPageIndex pages) {
        var quotes = new ArrayList<String>();
        for (var quote : entry.path("supportingQuotes")) {
            if (quote.isString()) quotes.add(quote.asString());
        }
        boolean changed = false;
        for (var node : entry.path("rule").path("sources")) {
            if (!(node instanceof ObjectNode source)) continue;
            var value = mapper.treeToValue(source, RequirementSource.class);
            var located = pages.locateParticipation(value, quotes);
            if (located.equals(value)) continue;
            if (located.location() != null) source.put("location", located.location());
            if (located.attachmentUrl() != null) source.put("attachmentUrl", located.attachmentUrl());
            if (located.preferredPdf() != null) source.set("preferredPdf", mapper.valueToTree(located.preferredPdf()));
            changed = true;
        }
        return changed;
    }
}
