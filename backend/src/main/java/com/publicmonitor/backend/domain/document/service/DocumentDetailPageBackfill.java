package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.entity.DocumentDetailSnapshot.State;
import com.publicmonitor.backend.domain.document.repository.DocumentAttachmentRepository;
import com.publicmonitor.backend.domain.document.repository.DocumentDetailSnapshotRepository;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.RequirementSource;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.ArrayList;
import java.util.HashMap;
import lombok.RequiredArgsConstructor;
import org.springframework.context.annotation.Lazy;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ObjectNode;

/** Supplement attachment references while preserving old display JSON and its analysis status. */
@Service
@Lazy
@RequiredArgsConstructor
public class DocumentDetailPageBackfill {
    private final DocumentDetailSnapshotRepository snapshots;
    private final DocumentAttachmentRepository attachments;
    private final ObjectMapper mapper;

    @Transactional
    public void supplement(Long id) {
        var snapshot = snapshots.findForUpdate(id).orElse(null);
        if (snapshot == null || snapshot.getState() != State.READY || snapshot.getPayloadJson() == null) return;
        var payload = mapper.readTree(snapshot.getPayloadJson());
        var guide = payload.path("participationGuide");
        var replacements = new HashMap<JsonNode, JsonNode>();
        var missing = new ArrayList<JsonNode>();
        for (var category : guide.path("categories")) {
            for (var row : category.path("rows")) {
                for (var entry : row.path("entries")) {
                    if (needsReference(entry)) missing.add(entry);
                }
            }
        }
        var submissions = new ArrayList<JsonNode>();
        for (var document : payload.path("submissionGuide").path("documents")) {
            if (needsPdf(document.path("source"))) submissions.add(document);
        }
        if (missing.isEmpty() && submissions.isEmpty()) return;
        var pages = new AttachmentPageIndex(attachments.findAllByDocumentVersionId(id));
        boolean changed = false;
        for (var document : submissions) {
            var item = mapper.treeToValue(document, SubmissionDocument.class);
            var target = pages.locate(item).source().preferredPdf();
            if (target != null && document.path("source") instanceof ObjectNode source) {
                source.set("preferredPdf", mapper.valueToTree(target));
                changed = true;
            }
        }
        for (var entry : missing) {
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
        snapshot.supplementPageLocations(mapper.writeValueAsString(payload));
    }

    private static boolean needsPdf(JsonNode source) {
        return "ATTACHMENT".equals(source.path("origin").asString(""))
                && !source.path("preferredPdf").isObject()
                && AttachmentPageIndex.canPreferPdf(source.path("attachmentName").asString(""));
    }

    private static boolean needsReference(JsonNode entry) {
        if (!"VERIFIED".equals(entry.path("displayStatus").asString(""))) return false;
        for (var source : entry.path("rule").path("sources")) {
            if ("ATTACHMENT".equals(source.path("origin").asString(""))
                    && (needsPdf(source) || !AttachmentPageIndex.hasPage(source.path("location").asString(""))
                    || source.path("attachmentUrl").asString("").isBlank())) return true;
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
