package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.client.SubmissionNotesContract.ConditionAddition;
import com.publicmonitor.backend.domain.document.client.SubmissionNotesContract.MissingDocument;
import com.publicmonitor.backend.domain.document.client.SubmissionNotesContract.Response;
import com.publicmonitor.backend.domain.document.client.SubmissionNotesContract.SelectedCondition;
import com.publicmonitor.backend.domain.document.service.SubmissionNotesProjection.Input;
import com.publicmonitor.backend.domain.document.service.SubmissionNotesProjection.Origin;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.RequirementSource;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Objects;
import java.util.regex.Pattern;

/** Review can add a verified source row or a local instruction, never replace the parser's catalog. */
final class SubmissionReview {
    private static final Pattern SECTION = Pattern.compile("(?:제출|신청|접수|구비)\\h*(?:서류|자료|목록)");
    private static final Pattern OTHER = Pattern.compile("(?m)^\\h*(?:[□■○◦●ㅇ•·-]|\\d+[.)])?\\h*"
            + "(?:문의처|평가\\h*기준|선정\\h*절차|지원\\h*자격|작성\\h*예시|참고\\h*자료|첨부\\h*목록|"
            + "신청\\h*방법|접수\\h*방법|\\[파일:|\\[일부 원문 생략)");
    private static final Pattern LIMIT = Pattern.compile("경우|해당|한함|한해|한하여|대상만|기관만|면제|제외|택\\h*1");
    private static final Pattern OPTIONAL = Pattern.compile("선택|자율\\h*제출|희망");
    private static final Pattern NEXT_ROW = Pattern.compile("\\R\\h*(?:[①-⑳]|[（(]?\\d+[.)）]|[가-하A-Za-z][.)])\\h*\\S");
    private static final Pattern POSSIBILITY = Pattern.compile("가능|할\\h*수\\h*있");
    private static final Pattern COPY = Pattern.compile("(원본|사본)\\h*(?:각\\h*)?(\\d+)\\h*(부|매)");
    private static final Pattern CONTINUATION = Pattern.compile("\\s*(?:(?:및|또는)\\h+|(?:각\\h*)?\\d+\\h*(?:부|매))");
    private static final Pattern NOT_DOCUMENT = Pattern.compile("유의사항|작성\\h*예시|견본|문의처|권장|제출\\h*(?:불필요|생략|면제|방법|기한)|제출하지");
    record Result(List<SubmissionDocument> documents, boolean incomplete) {}
    private SubmissionReview() {}

    static Result merge(List<SubmissionDocument> raw, List<SubmissionDocument> prepared, Input input, Response response) {
        var documents = new ArrayList<>(prepared);
        var reviewed = new HashSet<String>();
        boolean partial = false;
        var additions = response.conditionAdditions();
        if (additions != null && additions.size() > 100) return new Result(prepared, true);
        if (additions != null) for (var addition : additions) {
            int index = target(raw, input, addition);
            if (index < 0 || !reviewed.add(addition.documentId())) {
                partial = true;
                continue;
            }
            var base = prepared.get(index);
            var conditions = new LinkedHashSet<>(base.conditions());
            partial |= !append(conditions, addition.conditions(), addition.quote());
            if (conditions.size() == base.conditions().size()) continue;
            var source = base.source();
            if (addition.quote().contains(source.excerpt()) || source.excerpt().endsWith("\n" + first(addition.quote()))) {
                source = new RequirementSource(source.origin(), source.attachmentName(), source.sectionTitle(),
                        source.location(), addition.quote(), source.attachmentUrl(), source.preferredPdf());
            }
            documents.set(index, new SubmissionDocument(base.title(), base.detail(), base.requirementLevel(),
                    base.stage(), base.appliesTo(), source, base.documentNames(), List.copyOf(conditions), base.formats()));
        }

        var missing = response.missingDocuments();
        if (missing == null || missing.isEmpty()) return new Result(List.copyOf(documents), partial);
        if (missing.size() > 100) return new Result(List.copyOf(documents), true);
        for (var row : missing) {
            var origin = row == null || row.sourceId() == null ? null : input.origins().get(row.sourceId());
            int position = position(row, origin);
            if (position < 0) { partial = true; continue; }
            String quote = origin.text().substring(position, position + row.quote().length());
            String title = quote.contains("\t")
                    ? tableTitle(origin.text(), position, quote, row.requirementLevel())
                    : originalTitle(quote);
            String stage = SubmissionDocumentResolver.stage(row.heading(), "");
            if (title == null || !validTitle(title, row.requirementLevel(), quote)
                    || documents.stream().anyMatch(doc -> duplicate(doc, origin, stage, title, quote))) {
                partial = true;
                continue;
            }
            var conditions = new LinkedHashSet<String>();
            partial |= !append(conditions, row.conditions(), quote);
            var source = new RequirementSource(origin.fileName() == null ? "NOTICE_BODY" : "ATTACHMENT",
                    origin.fileName(), row.heading(), null, quote);
            var item = new SubmissionDocument(title, null, row.requirementLevel(), stage, null, source,
                    List.of(title), List.copyOf(conditions), SubmissionDocumentDisplay.formats(quote));
            int insert = documents.size();
            for (int i = 0; i < documents.size(); i++) {
                var ref = documents.get(i).source();
                if (ref != null && ref.excerpt() != null && Objects.equals(ref.attachmentName(), origin.fileName())
                        && origin.text().indexOf(ref.excerpt()) > position) {
                    insert = i;
                    break;
                }
            }
            documents.add(insert, input.pages().locate(item));
        }
        return new Result(List.copyOf(documents), partial);
    }

    private static int target(List<SubmissionDocument> raw, Input input, ConditionAddition addition) {
        if (addition == null || addition.documentId() == null || !oneRow(addition.quote())
                || addition.conditions() == null || addition.conditions().isEmpty()) return -1;
        var doc = input.documents().get(addition.documentId());
        if (doc == null || !addition.quote().contains(doc.title())) return -1;
        var catalog = input.request().documents();
        var ref = catalog.stream().filter(d -> d.id().equals(addition.documentId())).findFirst().orElse(null);
        if (ref == null || !input.origins().get(ref.sourceId()).text().contains(addition.quote())) return -1;
        // Require a unique row even if two stages request the same form.
        var matches = catalog.stream().filter(d -> d.sourceId().equals(ref.sourceId()) && d.title().equals(doc.title()))
                .filter(d -> addition.quote().contains(d.excerpt()) || d.excerpt().contains(addition.quote())
                        || d.excerpt().endsWith("\n" + first(addition.quote()))).toList();
        return matches.size() == 1 && matches.getFirst().equals(ref) ? raw.indexOf(doc) : -1;
    }

    private static boolean append(LinkedHashSet<String> result, List<SelectedCondition> additions, String quote) {
        if (additions == null || additions.size() > 12) return false;
        boolean valid = true;
        for (var c : additions) {
            if (c == null || c.quote() == null || c.quote().isBlank() || c.quote().length() > 2000
                    || !quote.contains(c.quote()) || !SubmissionNotesProjection.validSentence(c.quote(), c.text(), c.quote())
                    || POSSIBILITY.matcher(c.quote()).find() != POSSIBILITY.matcher(c.text()).find()
                    || !copies(c.quote()).equals(copies(c.text()))) {
                valid = false;
                continue;
            }
            if (!result.contains(SubmissionDocumentDisplay.readable(c.quote()))) result.add(c.text());
        }
        return valid;
    }

    private static List<String> copies(String text) {
        return COPY.matcher(text).results().map(m -> m.group(1) + m.group(2) + m.group(3)).toList();
    }

    private static String first(String quote) {
        return quote.lines().findFirst().orElse("").strip();
    }

    // A verified tab-separated row is not itself a title. Only a single unambiguous
    // name column with an explicit matching obligation can supply an unfamiliar name.
    private static String tableTitle(String text, int position, String quote, String level) {
        int start = text.lastIndexOf("[표]", position);
        int end = text.indexOf("[/표]", position);
        if (start < 0 || end < position + quote.length() || text.lastIndexOf("[/표]", position) > start
                || quote.contains("\n") || quote.contains("⏎") || position - start > 12000) return null;
        String[] header = text.substring(start + 3, position).strip().split("\\R", 2)[0].split("\t", -1);
        String[] cells = quote.split("\t", -1);
        if (cells.length != header.length) return null;
        String name = null, obligation = null;
        for (int i = 0; i < header.length; i++) {
            String value = cells[i].strip();
            switch (SubmissionMatrix.compact(header[i])) {
                case "제출서류", "제출자료", "서류명", "부속서류명", "제출서류명" -> {
                    if (name != null || value.matches(".*(?:[①-⑳]|https?://|마감|접수기간).*")) return null;
                    name = SubmissionDocumentResolver.cleanTitle(value);
                }
                case "필수여부", "제출여부", "필수선택", "제출구분" -> {
                    if (obligation != null) return null;
                    obligation = switch (SubmissionMatrix.compact(value)) {
                        case "필수", "필수제출" -> "MANDATORY";
                        case "해당시", "해당시필수", "해당시제출" -> "CONDITIONAL";
                        case "선택", "선택제출" -> "OPTIONAL";
                        default -> "";
                    };
                }
                case "번호", "순번", "연번" -> { if (!value.matches("\\d+[.)]?")) return null; }
                case "비고", "서식", "파일형식" -> {
                    if (!value.matches("(?i)-?|(?:\\[?서식\\h*\\d+\\]?|hwp[x]?|pdf|xlsx?|docx?)")) return null;
                }
                default -> { return null; }
            }
        }
        return level.equals(obligation) ? name : null;
    }

    private static String originalTitle(String quote) {
        var title = new StringBuilder();
        for (String line : quote.lines().map(String::strip).toList()) {
            if (line.isBlank()) continue;
            if (line.matches("^[*※].*")) break;
            if (!title.isEmpty() && line.matches(".*(?:제출|날인|서명|작성|발급)(?:\\h*가능|\\h*필수|합니다|해 주세요)?[.。]?")) break;
            if (!title.isEmpty()) title.append(' ');
            title.append(line);
        }
        return SubmissionListSyntax.unmarked(title.toString()).replaceFirst("^[A-Za-z][.)]\\h+", "");
    }

    private static boolean validTitle(String title, String level, String quote) {
        if (title.isBlank() || title.length() > 1000 || title.matches("(?s).*[\\p{C}<>].*")
                || NOT_DOCUMENT.matcher(title).find() || title.matches(".*(?:합니다|주세요|바랍니다|됩니다)[.!。]?")
                || title.matches(".*(?:및|또는|[,·])$")) return false;
        return switch (level) {
            case "MANDATORY" -> !LIMIT.matcher(title).find() && !OPTIONAL.matcher(title).find();
            case "OPTIONAL" -> OPTIONAL.matcher(quote).find();
            case "CONDITIONAL" -> LIMIT.matcher(quote).find();
            default -> false;
        };
    }

    private static boolean duplicate(SubmissionDocument doc, Origin origin, String stage, String title, String quote) {
        var source = doc.source();
        if (source == null || !Objects.equals(source.attachmentName(), origin.fileName())) return false;
        if (stage != null && doc.stage() != null && !stage.equals(doc.stage())) return false;
        if (doc.title().replaceAll("\\s+", "").equals(title.replaceAll("\\s+", ""))) return true;
        String excerpt = source.excerpt();
        if (excerpt == null || excerpt.isBlank()) return false;
        // A different numbered row can be embedded in the preceding item's explanation.
        String firstLine = first(quote);
        if (firstLine.matches("^(?:[①-⑳]|\\d+[.)]|[가-하][.)]).*")
                && excerpt.lines().anyMatch(line -> line.strip().equals(firstLine))
                && !firstLine.replaceAll("\\s+", "").contains(doc.title().replaceAll("\\s+", ""))) return false;
        return excerpt.lines().anyMatch(line -> line.strip().equals(firstLine))
                || quote.contains(excerpt) || excerpt.contains(quote);
    }

    private static boolean oneRow(String quote) {
        return quote != null && !quote.isBlank() && quote.length() <= 8000
                && !NEXT_ROW.matcher(quote).find() && !OTHER.matcher(quote).find()
                && quote.lines().skip(1).noneMatch(line -> SubmissionListSyntax.document(line.strip())
                        && !SubmissionListSyntax.marker(line).isEmpty());
    }

    private static int position(MissingDocument row, Origin origin) {
        if (origin == null || row.heading() == null || row.heading().length() > 160
                || !SECTION.matcher(row.heading()).find() || row.heading().matches(".*(?:예시|참고|견본|목차).*")
                || row.requirementLevel() == null || !oneRow(row.quote())) return -1;
        String text = origin.text();
        for (int start = text.indexOf(row.quote()); start >= 0; start = text.indexOf(row.quote(), start + 1)) {
            int heading = text.lastIndexOf(row.heading(), start);
            if (heading < 0 || start - heading > 12000 || OTHER.matcher(text).region(heading, start).find()) continue;
            // The source, not the model, defines the full row, including qualifiers and copy counts.
            int lineStart = text.lastIndexOf('\n', start - 1) + 1;
            int end = start + row.quote().length();
            int lineEnd = text.indexOf('\n', end);
            if (!text.substring(lineStart, start).isBlank()
                    || !text.substring(end, lineEnd < 0 ? text.length() : lineEnd).isBlank()) continue;
            // A wrapped quantity or alternative on the following line still belongs to this document.
            if (lineEnd >= 0 && CONTINUATION.matcher(text).region(lineEnd, text.length()).lookingAt()) continue;
            return start;
        }
        return -1;
    }
}
