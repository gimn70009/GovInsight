package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.*;
import java.util.*;
import java.util.regex.Pattern;
import static com.publicmonitor.backend.domain.document.client.SubmissionNotesContract.*;

/** Maps model IDs only to this version's original sources and document rows. */
final class SubmissionNotesProjection {
    private static final Pattern NUMBER = Pattern.compile("\\d+(?:[.,]\\d+)*");
    private static final Pattern MEASURE = Pattern.compile("\\d+(?:[.,]\\d+)*\\s*(?:개월|시간|천원|만원|억원|년|월|일|시|분|부|매|개|건|원|쪽|%|MB|KB|GB)", Pattern.CASE_INSENSITIVE);
    private static final Pattern BOUND = Pattern.compile("이상|이하|미만|초과|이내|이전|이후");
    private static final Pattern NEGATIVE = Pattern.compile("불가|불허|금지|않|없|면제|생략|제외|불필요|무효|미인정");
    private static final Pattern EXCLUSIVE = Pattern.compile("오직|한하여|한해|한정|(?<![다미])만(?=\\s|[)）.,]|$)");
    private static final Pattern EXCEPTION = Pattern.compile("다만|경우|한하여|한해|해당|제외|면제|예외");
    record Origin(String id, String text, String fileName) {}
    record Input(Request request, Map<String, Origin> origins, Map<String, SubmissionDocument> documents,
                 AttachmentPageIndex pages) {
        Input(Request request, Map<String, Origin> origins, Map<String, SubmissionDocument> documents) {
            this(request, origins, documents, new AttachmentPageIndex(List.of()));
        }
    }
    private SubmissionNotesProjection() {}

    static Input input(String body, List<DocumentAttachment> attachments, SubmissionGuide raw) {
        var origins = new LinkedHashMap<String, Origin>();
        boolean incomplete = add(origins, body, null);
        for (var file : attachments) {
            if (!SubmissionDocumentResolver.eligibleFile(file.getFileName())) continue;
            if (file.getParseStatus() != AttachmentParseStatus.COMPLETED) { incomplete = true; continue; }
            incomplete |= add(origins, file.getExtractedText(), file.getFileName());
        }
        var documents = new LinkedHashMap<String, SubmissionDocument>();
        var catalog = new ArrayList<com.publicmonitor.backend.domain.document.client.SubmissionNotesContract.Document>();
        int remainingConditions = 24;
        for (var doc : raw.documents()) {
            if (catalog.size() >= 100) { incomplete = true; break; }
            if (doc.source() == null || doc.source().excerpt() == null || doc.source().excerpt().length() > 8000
                    || doc.title() == null || doc.title().length() > 1000) continue;
            var matches = origins.values().stream().filter(origin ->
                    (origin.fileName() == null ? "NOTICE_BODY" : "ATTACHMENT").equals(doc.source().origin())
                    && Objects.equals(origin.fileName(), doc.source().attachmentName())
                    && origin.text().contains(doc.source().excerpt())).toList();
            // Repeated exports of one named attachment may contain identical evidence.
            // Use the first exact source in resolver order; never match another file or rewritten text.
            if (matches.isEmpty()) continue;
            String id = "d" + catalog.size();
            var conditions = doc.conditions().stream().limit(remainingConditions)
                    .takeWhile(c -> c.length() <= 200).toList();
            remainingConditions -= conditions.size();
            catalog.add(new com.publicmonitor.backend.domain.document.client.SubmissionNotesContract.Document(
                    id, doc.title(), matches.getFirst().id(), doc.source().excerpt(), doc.stage(), doc.appliesTo(),
                    conditions, doc.requirementLevel()));
            documents.put(id, doc);
        }
        return new Input(new Request(origins.values().stream().map(s -> new Source(s.id(), s.text())).toList(),
                catalog, incomplete), origins, documents, new AttachmentPageIndex(attachments));
    }
    private static boolean add(Map<String, Origin> origins, String text, String fileName) {
        if (text == null || text.isBlank()) return fileName != null;
        int used = origins.values().stream().mapToInt(o -> o.text().length()).sum();
        int limit = Math.min(200_000, 600_000 - used);
        if (origins.size() >= 16 || limit <= 0) return true;
        String id = "s" + origins.size();
        origins.put(id, new Origin(id, text.substring(0, Math.min(limit, text.length())), fileName));
        return text.length() > limit;
    }
    static SubmissionGuide guide(SubmissionGuide raw, Input input, Response response) {
        if (response == null || response.notes() == null || response.notes().size() > 30 || response.status() == null
                || !List.of("READY", "PARTIAL", "UNAVAILABLE", "PENDING").contains(response.status()))
            return new SubmissionGuide(raw.documents().stream().map(SubmissionTitleCondition::explain).toList(), List.of(), "UNAVAILABLE");
        if (List.of("PENDING", "UNAVAILABLE").contains(response.status()))
            return new SubmissionGuide(raw.documents().stream().map(SubmissionTitleCondition::explain).toList(), List.of(), response.status());
        var notes = new LinkedHashSet<SubmissionNote>();
        var explainedTitles = new HashSet<SubmissionDocument>();
        boolean rejected = input.request().incomplete();
        for (var note : response.notes()) {
            if (!valid(note, input)) { rejected = true; continue; }
            var origin = input.origins().get(note.sourceId());
            var target = note.documentId() == null ? null : input.documents().get(note.documentId());
            String scope = "COMMON".equals(note.scope()) ? null : target == null ? note.appliesTo()
                    : target.title() + (target.appliesTo() == null || target.appliesTo().isBlank() ? "" : " · " + target.appliesTo());
            var span = evidenceSpan(origin.text(), note.quote(), note.scopeQuote());
            if (span == null || span.end() - span.start() > 8000) { rejected = true; continue; }
            var source = new RequirementSource(origin.fileName() == null ? "NOTICE_BODY" : "ATTACHMENT",
                    origin.fileName(), "제출 유의사항", target == null ? null : target.source().location(),
                    origin.text().substring(span.start(), span.end()));
            notes.add(new SubmissionNote(note.text(), scope, source));
            // Only a validated explanation quoting the full title can replace its raw echo.
            if (target != null && note.quote().contains(target.title())) explainedTitles.add(target);
        }
        var rewrites = SubmissionConditionRewrite.validated(input, response.rewrites());
        var documents = raw.documents().stream().map(doc -> {
            var prepared = SubmissionTitleCondition.explain(withoutExplainedTitle(doc, explainedTitles));
            return SubmissionConditionRewrite.apply(prepared, rewrites.get(doc));
        }).toList();
        var merged = SubmissionReview.merge(raw.documents(), documents, input, response);
        return new SubmissionGuide(merged.documents(), List.copyOf(notes),
                rejected || merged.incomplete() ? "PARTIAL" : response.status());
    }
    private record EvidenceSpan(int start, int end) {}

    private static EvidenceSpan evidenceSpan(String source, String quote, String scopeQuote) {
        // The same clause can occur in a summary and the full attachment. Pair nearby occurrences
        // instead of joining the first quote to an unrelated, later scope and losing valid notes.
        int quoteAt = source.indexOf(quote), scopeAt = source.indexOf(scopeQuote);
        EvidenceSpan closest = null;
        while (quoteAt >= 0 && scopeAt >= 0) {
            int start = Math.min(quoteAt, scopeAt);
            int end = Math.max(quoteAt + quote.length(), scopeAt + scopeQuote.length());
            if (closest == null || end - start < closest.end() - closest.start()) {
                closest = new EvidenceSpan(start, end);
                if (end - start == Math.max(quote.length(), scopeQuote.length())) return closest;
            }
            // Both cursors move only forwards, including for heavily repeated OCR fragments.
            if (quoteAt < scopeAt) quoteAt = source.indexOf(quote, quoteAt + 1);
            else scopeAt = source.indexOf(scopeQuote, scopeAt + 1);
        }
        return closest;
    }

    private static SubmissionDocument withoutExplainedTitle(SubmissionDocument doc, Set<SubmissionDocument> explained) {
        if (!explained.contains(doc)) return doc;
        var conditions = doc.conditions().stream()
                .filter(condition -> !displayKey(condition).equals(displayKey(doc.title()))).toList();
        if (conditions.equals(doc.conditions())) return doc;
        return new SubmissionDocument(doc.title(), doc.detail(), doc.requirementLevel(), doc.stage(), doc.appliesTo(),
                doc.source(), doc.documentNames(), conditions, doc.formats());
    }
    private static String displayKey(String text) {
        return text.strip().replaceFirst("[.。]$", "").replaceAll("\\s+", "");
    }
    private static boolean valid(Note note, Input input) {
        if (note == null || note.sourceId() == null || note.text() == null || note.quote() == null
                || note.scopeQuote() == null || note.scope() == null) return false;
        var origin = input.origins().get(note.sourceId());
        if (origin == null || note.quote().isBlank() || note.quote().length() > 2000
                || note.scopeQuote().isBlank() || note.scopeQuote().length() > 2000
                || !origin.text().contains(note.quote()) || !origin.text().contains(note.scopeQuote())) return false;
        var numericDocument = input.request().documents().stream().filter(d -> "DOCUMENT".equals(note.scope())
                && d.id().equals(note.documentId()) && d.sourceId().equals(note.sourceId())).findFirst();
        String numericQuote = numericDocument.map(d -> SubmissionQuantityEvidence.comparisonQuote(
                note.quote(), d.title(), d.excerpt())).orElse(note.quote());
        return validSentence(note.quote(), note.text(), numericQuote) && validScope(note, input);
    }

    static boolean validSentence(String quote, String text, String numericQuote) {
        if (text == null) return false;
        if (text.isBlank() || text.length() > 800 || !text.equals(text.strip()) || !text.matches("(?s).*(?:다|요)\\.")
                || text.matches("(?s).*[\\p{Co}\\p{Cs}\\p{Cc}�⏎□■▣].*")
                || text.matches("(?s).*<[^>]+>.*") || text.matches("^[*#•※].*")) return false;
        if (!tokens(NUMBER, text).equals(tokens(NUMBER, numericQuote))
                || !tokens(MEASURE, text).equals(tokens(MEASURE, numericQuote))
                || !new HashSet<>(tokens(BOUND, text)).equals(new HashSet<>(tokens(BOUND, quote)))
                || NEGATIVE.matcher(text).find() != NEGATIVE.matcher(quote).find()
                || (EXCEPTION.matcher(quote).find() && !EXCEPTION.matcher(text).find())) return false;
        return !EXCLUSIVE.matcher(text).find() || EXCLUSIVE.matcher(quote).find();
    }

    private static boolean validScope(Note note, Input input) {
        if ("DOCUMENT".equals(note.scope())) {
            var target = note.documentId() == null ? null : input.documents().get(note.documentId());
            var catalog = input.request().documents().stream().filter(d -> d.id().equals(note.documentId())).findFirst();
            var peers = input.request().documents().stream().filter(d -> catalog.isPresent()
                    && d.sourceId().equals(catalog.get().sourceId()) && d.title().equals(catalog.get().title())).toList();
            boolean distinctRow = peers.size() < 2 || (target != null
                    && note.scopeQuote().contains(target.source().excerpt())
                    && peers.stream().filter(d -> !d.id().equals(note.documentId()))
                            .noneMatch(d -> note.scopeQuote().contains(d.excerpt())));
            return distinctRow && target != null && note.appliesTo() == null && catalog.isPresent()
                    && catalog.get().sourceId().equals(note.sourceId())
                    && (note.scopeQuote().contains(target.title()) || note.scopeQuote().contains(target.source().excerpt()));
        }
        if (note.documentId() != null) return false;
        if ("COMMON".equals(note.scope())) return note.appliesTo() == null;
        return "UNRESOLVED".equals(note.scope()) && note.appliesTo() != null && !note.appliesTo().isBlank()
                && note.scopeQuote().contains(note.appliesTo());
    }
    private static List<String> tokens(Pattern pattern, String text) {
        return pattern.matcher(text).results().map(m -> m.group().replaceAll("[\\s,]", "").toLowerCase(Locale.ROOT)).sorted().toList();
    }
}
