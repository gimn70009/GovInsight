package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.*;
import java.util.HashSet;
import java.util.List;

/** Only version-specific derived sections are stored; live run/analysis state stays a DB read. */
public record DocumentDetailPayload(List<ResponsibleOrganization> responsibleOrganizations,
                                    SubmissionGuide submissionGuide, ParticipationGuide participationGuide,
                                    BusinessTypeSummary businessType) {
    boolean pending() {
        return "PENDING".equals(participationGuide.rewriteStatus()) || "PENDING".equals(submissionGuide.notesStatus());
    }
    public static DocumentDetailPayload empty(String status) {
        return new DocumentDetailPayload(List.of(), new SubmissionGuide(List.of(), List.of(), status),
                new ParticipationGuide(List.of(), List.of(), List.of(), List.of(), status), null);
    }
    DocumentDetailPayload withoutPersonnelNames() {
        if (responsibleOrganizations == null || responsibleOrganizations.isEmpty()) return this;
        var institutions = responsibleOrganizations.stream()
                .filter(item -> !ResponsibleOrganizationNames.describesPerson(item.name())).toList();
        return institutions.size() == responsibleOrganizations.size() ? this
                : new DocumentDetailPayload(institutions, submissionGuide, participationGuide, businessType);
    }
    // Previously saved snapshots bypass the rewrite projection. Check only the saved display
    // fields so a detail read never needs the original attachments or a new model call.
    DocumentDetailPayload withoutUnconfirmedConditions() {
        var guide = participationGuide;
        if (guide.categories() == null || guide.categories().isEmpty()) return this;
        var rejected = new HashSet<ParticipationRule>();
        for (var category : guide.categories()) for (var row : category.rows()) for (var entry : row.entries()) {
            if (!"VERIFIED".equals(entry.displayStatus())) continue;
            var quotes = entry.supportingQuotes();
            if (ParticipationEvidenceQuality.missingCondition(entry.rule().text(),
                    quotes == null ? "" : String.join("\n", quotes)) != null) rejected.add(entry.rule());
        }
        if (rejected.isEmpty()) return this;
        var categories = guide.categories().stream().map(category -> new ParticipationCategory(
                category.code(), category.label(), category.rows().stream().map(row -> {
                    var entries = row.entries().stream().filter(e -> !rejected.contains(e.rule())).toList();
                    if (entries.size() == row.entries().size()) return row;
                    boolean verified = entries.stream().anyMatch(e -> "VERIFIED".equals(e.displayStatus()));
                    return new ParticipationCriterionRow(row.code(), row.label(), verified ? "STATED" : "REVIEW_REQUIRED", entries);
                }).toList())).toList();
        boolean verified = categories.stream().flatMap(c -> c.rows().stream()).flatMap(r -> r.entries().stream())
                .anyMatch(e -> "VERIFIED".equals(e.displayStatus()));
        var rules = guide.rules().stream().filter(rule -> !rejected.contains(rule)).toList();
        String status = "PENDING".equals(guide.rewriteStatus()) ? "PENDING" : verified ? "PARTIAL" : "UNAVAILABLE";
        return new DocumentDetailPayload(responsibleOrganizations, submissionGuide,
                new ParticipationGuide(guide.conditions(), rules, guide.variants(), categories, status), businessType);
    }
    DocumentDetailPayload refreshing() {
        return new DocumentDetailPayload(responsibleOrganizations,
                new SubmissionGuide(submissionGuide.documents(), submissionGuide.notes(), "PENDING"),
                new ParticipationGuide(participationGuide.conditions(), participationGuide.rules(), participationGuide.variants(),
                        participationGuide.categories(), "PENDING"), businessType);
    }
    DocumentDetailPayload preservePendingContent(DocumentDetailPayload previous) {
        var old = previous.refreshing();
        boolean keepSubmission = "PENDING".equals(submissionGuide.notesStatus())
                && (!previous.submissionGuide.documents().isEmpty() || !previous.submissionGuide.notes().isEmpty());
        boolean keepParticipation = "PENDING".equals(participationGuide.rewriteStatus())
                && (!previous.participationGuide.rules().isEmpty() || !previous.participationGuide.conditions().isEmpty()
                    || !previous.participationGuide.categories().isEmpty());
        return new DocumentDetailPayload(responsibleOrganizations,
                keepSubmission ? old.submissionGuide : submissionGuide,
                keepParticipation ? old.participationGuide : participationGuide, businessType);
    }
    DocumentDetailPayload failed() {
        return new DocumentDetailPayload(responsibleOrganizations,
                new SubmissionGuide(submissionGuide.documents(), submissionGuide.notes(),
                        submissionGuide.documents().isEmpty() && submissionGuide.notes().isEmpty() ? "UNAVAILABLE" : "PARTIAL"),
                new ParticipationGuide(participationGuide.conditions(), participationGuide.rules(), participationGuide.variants(),
                        participationGuide.categories(), participationGuide.rules().isEmpty() ? "UNAVAILABLE" : "PARTIAL"), businessType);
    }
}
