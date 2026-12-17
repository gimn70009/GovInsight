package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.PdfReference;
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

/** Page numbers are local to one identified attachment. */
final class AttachmentPageIndex {
    private static final JsonMapper JSON = JsonMapper.builder().build();
    private static final Pattern MARKER = Pattern.compile("(?m)^\\[PDF ([1-9]\\d{0,3})페이지 시각 판독]\\R");
    private static final Pattern TABLE_MARKER = Pattern.compile("(?m)^\\h*\\[/?표]\\h*$");
    private static final Pattern LAYOUT = Pattern.compile("[\\s\\p{Z}⏎\\u200B]+");
    private static final Pattern OVERPRINT = Pattern.compile("(?:([가-힣()])\\1){3,}+");
    private static final Pattern EDITABLE = Pattern.compile("(?i)^(.+)\\.(?:hwpx?|docx|xlsx)$");
    private static final Pattern SPACING = Pattern.compile("[\\s\\p{Z}·ㆍ‧•⏎\\u200B]+");
    private static final Pattern NUMBERED = Pattern.compile("\\d+\\h*(?:쪽|페이지)|(?:page|p\\.)\\h*\\d+", Pattern.CASE_INSENSITIVE);
    private final Map<String, List<DocumentAttachment>> files = new HashMap<>();
    private final Map<DocumentAttachment, List<Page>> loaded = new HashMap<>();
    private final Map<String, List<DocumentAttachment>> pdfs = new HashMap<>();
    private final Map<DocumentAttachment, String> texts = new HashMap<>();

    private record Stored(Boolean converted, List<List<String>> pages) {}
    private record Page(String label, String text, String withoutOverprint) {
        static Page converted(int number, String text) {
            String singleText = OVERPRINT.matcher(text).replaceAll(match -> {
                String pairs = match.group();
                var single = new StringBuilder(pairs.length() / 2);
                for (int i = 0; i < pairs.length(); i += 2) single.append(pairs.charAt(i));
                return single.toString();
            });
            return new Page("변환본 " + number + "쪽", text, singleText.equals(text) ? "" : singleText);
        }
    }

    AttachmentPageIndex(List<DocumentAttachment> attachments) {
        for (var file : attachments) {
            String name = file.getFileName();
            files.computeIfAbsent(name, ignored -> new ArrayList<>()).add(file);
            if (name != null && name.matches("(?i).+\\.pdf")) {
                pdfs.computeIfAbsent(name.substring(0, name.length() - 4), ignored -> new ArrayList<>()).add(file);
            }
        }
    }

    SubmissionDocument locate(SubmissionDocument item) {
        var source = item.source();
        if (source == null) return item;
        var located = resolveFile(source, item.title(), List.of());
        if (located == item.source()) return item;
        return new SubmissionDocument(item.title(), item.detail(), item.requirementLevel(), item.stage(), item.appliesTo(),
                located, item.documentNames(), item.conditions(), item.formats());
    }

    RequirementSource locateParticipation(RequirementSource source, List<String> quotes) {
        return resolveFile(source, null, quotes);
    }

    private RequirementSource resolveFile(RequirementSource source, String title, List<String> quotes) {
        if (!"ATTACHMENT".equals(source.origin()) || source.attachmentName() == null
                || source.excerpt() == null || source.excerpt().isBlank()) return source;
        var candidates = files.get(source.attachmentName());
        if (candidates == null) return source;
        if (candidates.size() == 1) return reference(source, title, quotes, candidates.getFirst());
        // Identical display names can refer to different downloads. Keep the exact
        // source section intact, including the distinctions lost in normalized text.
        var matches = candidates.stream().filter(file -> file.getExtractedText() != null
                && file.getExtractedText().contains(source.excerpt())).limit(2).toList();
        if (matches.size() != 1) return source;
        var file = matches.getFirst();
        var linked = new RequirementSource(source.origin(), source.attachmentName(), source.sectionTitle(),
                source.location(), source.excerpt(), file.getDownloadUrl());
        return reference(linked, title, quotes, file);
    }

    private RequirementSource reference(RequirementSource source, String title, List<String> quotes, DocumentAttachment file) {
        var original = locate(source, title, quotes, file);
        if (!"ATTACHMENT".equals(source.origin()) || source.excerpt() == null || source.excerpt().isBlank()
                || pdfs.isEmpty()) return original;
        var stem = EDITABLE.matcher(file.getFileName());
        if (!stem.matches()) return original;
        var candidates = pdfs.get(stem.group(1));
        if (candidates == null || candidates.size() != 1) return original;
        var pdf = candidates.getFirst();
        String text = texts.computeIfAbsent(pdf, AttachmentPageIndex::fullText);
        if (text.isEmpty() || !text.equals(texts.computeIfAbsent(file, AttachmentPageIndex::fullText))) return original;
        String excerpt = content(source.excerpt());
        if (excerpt.isEmpty() || !text.contains(excerpt)) return original;
        // Keep the extraction source intact. The PDF may have entirely different page boundaries.
        var citation = new RequirementSource("ATTACHMENT", pdf.getFileName(), source.sectionTitle(), null, source.excerpt());
        var target = locate(citation, title, quotes, pdf);
        return new RequirementSource(original.origin(), original.attachmentName(), original.sectionTitle(), original.location(),
                original.excerpt(), original.attachmentUrl(), new PdfReference(pdf.getFileName(), pdf.getDownloadUrl(), target.location()));
    }

    private static String fullText(DocumentAttachment file) {
        String text = file.getExtractedText();
        if (file.getParseStatus() != AttachmentParseStatus.COMPLETED || text == null
                || text.contains("[일부 원문 생략") || text.contains("\uFFFD")) return "";
        // HWP extraction can prepend selected OCR readings before the complete original.
        if (MARKER.matcher(text).lookingAt()) {
            String separator = "\n[문서 전체 텍스트 추출]\n";
            int start = text.indexOf(separator);
            if (start < 0) return "";
            text = text.substring(start + separator.length());
        }
        return content(text);
    }

    private static String content(String text) {
        // Preserve numbers, signs, and punctuation when deciding whether two exports agree.
        String body = TABLE_MARKER.matcher(text).replaceAll("");
        return LAYOUT.matcher(Normalizer.normalize(body, Normalizer.Form.NFC)).replaceAll("");
    }

    static boolean hasPage(String location) {
        return location != null && NUMBERED.matcher(location).find();
    }

    static boolean canPreferPdf(String name) {
        return EDITABLE.matcher(name).matches();
    }

    private RequirementSource locate(RequirementSource source, String documentTitle, List<String> quotes, DocumentAttachment file) {
        if (source == null || !"ATTACHMENT".equals(source.origin()) || source.attachmentName() == null
                || source.excerpt() == null || source.excerpt().isBlank()
                || hasPage(source.location())) return source;
        var pages = loaded.computeIfAbsent(file, AttachmentPageIndex::load);
        if (pages.isEmpty()) return source;
        String quote = normalize(source.excerpt());
        if (quote.isEmpty()) return source;
        var matches = matches(pages, quote);
        // Converted HWP boldface can render consecutive glyphs twice. Match only the
        // entire original citation, never a shortened title or a modified number.
        if (matches.isEmpty() && documentTitle != null && quote.length() >= 8) {
            matches = pages.stream().filter(page -> page.withoutOverprint().contains(quote)).limit(2).toList();
        }
        // Table column order and line breaks may differ after rendering. A distinctive title
        // is a fallback only when present in the actual quote, never a tie-breaker.
        if (matches.isEmpty() && file.getPageTextsJson() != null && documentTitle != null) {
            String title = normalize(documentTitle);
            if (title.length() >= 8 && quote.contains(title)) matches = matches(pages, title);
        }
        // A qualification section may span pages. Use only verbatim support from this
        // section, and only if all its qualifying quotations occur together on one page.
        if (matches.isEmpty() && !quotes.isEmpty()) {
            var fragments = quotes.stream().filter(source.excerpt()::contains)
                    .map(AttachmentPageIndex::normalize).filter(text -> text.length() >= 8).distinct().toList();
            if (!fragments.isEmpty()) {
                matches = pages.stream().filter(page -> fragments.stream().allMatch(page.text()::contains))
                        .limit(2).toList();
            }
        }
        if (matches.size() != 1) return source;
        String location = matches.getFirst().label();
        if (source.location() != null && !source.location().isBlank()) location += " · " + source.location();
        return new RequirementSource(source.origin(), source.attachmentName(), source.sectionTitle(), location,
                source.excerpt(), source.attachmentUrl());
    }

    private static List<Page> matches(List<Page> pages, String value) {
        return pages.stream().filter(page -> page.text().contains(value)).limit(2).toList();
    }

    private static String normalize(String text) {
        // Table delimiters are inserted by extraction and are absent in the rendered file.
        text = TABLE_MARKER.matcher(text).replaceAll("");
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
                int number = result.size() + 1;
                // Native text and OCR from the same page count once. Never match across variants.
                String text = normalize(String.join("\u0000", variants));
                result.add(data.converted() ? Page.converted(number, text) : new Page(number + "쪽", text, ""));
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
            pages.add(Page.converted(Integer.parseInt(number), normalize(text.substring(start, next ? markers.start() : end))));
        } while (next);
        return pages;
    }
}
