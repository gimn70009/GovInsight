package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.RequirementSource;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.json.JsonMapper;

/** Page numbers are local to one attachment, never inferred from adjacent submission rows. */
final class SubmissionPageIndex {
    private static final JsonMapper JSON = JsonMapper.builder().build();
    private static final Pattern MARKER = Pattern.compile("(?m)^\\[PDF ([1-9]\\d{0,3})페이지 시각 판독]\\R");
    private static final Pattern SPACING = Pattern.compile("[\\s\\p{Z}·ㆍ‧•⏎\\u200B]+");
    private static final Pattern NUMBERED = Pattern.compile("\\d+\\h*(?:쪽|페이지)|(?:page|p\\.)\\h*\\d+", Pattern.CASE_INSENSITIVE);
    private final Map<String, DocumentAttachment> files = new HashMap<>();
    private final Map<String, List<Page>> loaded = new HashMap<>();

    private record Stored(Boolean converted, List<List<String>> pages) {}
    private record Page(String label, String text) {}

    SubmissionPageIndex(List<DocumentAttachment> attachments) {
        for (var file : attachments) {
            String name = file.getFileName();
            files.put(name, files.containsKey(name) ? null : file);
        }
    }

    SubmissionDocument locate(SubmissionDocument item) {
        var source = item.source();
        if (source == null || !"ATTACHMENT".equals(source.origin()) || source.attachmentName() == null
                || source.excerpt() == null || source.excerpt().isBlank()
                || (source.location() != null && NUMBERED.matcher(source.location()).find())) return item;
        var file = files.get(source.attachmentName());
        if (file == null) return item;
        var pages = loaded.computeIfAbsent(source.attachmentName(), ignored -> load(file));
        if (pages.isEmpty()) return item;
        String quote = normalize(source.excerpt());
        if (quote.isEmpty()) return item;
        var matches = matches(pages, quote);
        // Table column order and line breaks may differ after rendering. A distinctive title
        // is a fallback only when present in the actual quote, never a tie-breaker.
        if (matches.isEmpty() && file.getPageTextsJson() != null && item.title() != null) {
            String title = normalize(item.title());
            if (title.length() >= 8 && quote.contains(title)) matches = matches(pages, title);
        }
        if (matches.size() != 1) return item;
        String location = matches.getFirst().label();
        if (source.location() != null && !source.location().isBlank()) location += " · " + source.location();
        var located = new RequirementSource(source.origin(), source.attachmentName(), source.sectionTitle(), location, source.excerpt());
        return new SubmissionDocument(item.title(), item.detail(), item.requirementLevel(), item.stage(), item.appliesTo(),
                located, item.documentNames(), item.conditions(), item.formats());
    }

    private static List<Page> matches(List<Page> pages, String value) {
        return pages.stream().filter(page -> page.text().contains(value)).limit(2).toList();
    }

    private static String normalize(String text) {
        return SPACING.matcher(Normalizer.normalize(text, Normalizer.Form.NFKC)).replaceAll("");
    }

    private static List<Page> load(DocumentAttachment file) {
        String json = file.getPageTextsJson();
        if (json == null) return legacyReadings(file.getExtractedText());
        try {
            var data = JSON.readValue(json, Stored.class);
            if (data == null || data.converted() == null || data.pages() == null
                    || data.pages().size() > (data.converted() ? 100 : 2000)) return List.of();
            var result = new ArrayList<Page>();
            for (var variants : data.pages()) {
                if (variants == null || variants.isEmpty() || variants.size() > 2 || variants.contains(null)) return List.of();
                String label = (data.converted() ? "변환본 " : "") + (result.size() + 1) + "쪽";
                // Native text and OCR from the same page count once. Never match across variants.
                result.add(new Page(label, normalize(String.join("\u0000", variants))));
            }
            return result;
        } catch (JacksonException ignored) {
            return List.of();
        }
    }

    private static List<Page> legacyReadings(String text) {
        if (text == null || !text.startsWith("[PDF ")) return List.of();
        int end = text.indexOf("\n[문서 전체 텍스트 추출]");
        if (end < 0) return List.of();
        var markers = MARKER.matcher(text).region(0, end);
        if (!markers.lookingAt()) return List.of();
        var pages = new ArrayList<Page>();
        boolean next;
        do {
            String number = markers.group(1);
            int start = markers.end();
            next = markers.find();
            pages.add(new Page("변환본 " + number + "쪽", normalize(text.substring(start, next ? markers.start() : end))));
        } while (next);
        return pages;
    }
}
