package com.publicmonitor.backend.domain.document.client;

import java.util.List;

public final class SubmissionNotesContract {
    private SubmissionNotesContract() {}
    public record Source(String id, String text) {}
    public record Document(String id, String title, String sourceId, String excerpt, String stage, String appliesTo,
                           List<String> conditions, String requirementLevel) {}
    public record Request(List<Source> sources, List<Document> documents, boolean incomplete) {}
    public record Note(String sourceId, String quote, String text, String scope,
                       String documentId, String scopeQuote, String appliesTo) {}
    public record ConditionRewrite(String documentId, int conditionIndex, String text) {}
    public record SelectedCondition(String quote, String text) {}
    public record MissingDocument(String sourceId, String heading, String quote,
                                  String requirementLevel, List<SelectedCondition> conditions) {}
    public record ConditionAddition(String documentId, String quote, List<SelectedCondition> conditions) {}
    public record Response(List<Note> notes, String status, List<ConditionRewrite> rewrites,
                           List<MissingDocument> missingDocuments, List<ConditionAddition> conditionAdditions) {
        public Response(List<Note> notes, String status, List<ConditionRewrite> rewrites) {
            this(notes, status, rewrites, List.of(), List.of());
        }
        public Response(List<Note> notes, String status) { this(notes, status, List.of()); }
        public static Response unavailable() { return new Response(List.of(), "UNAVAILABLE"); }
    }
}
