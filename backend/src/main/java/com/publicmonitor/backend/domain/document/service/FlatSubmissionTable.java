package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.RequirementSource;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.regex.Pattern;

/** PDF text can retain column separators but lose row boundaries and [표] markers. */
final class FlatSubmissionTable {
    private static final Pattern HEADER = Pattern.compile("(?:제출서류|서류명|제출자료)\\t제출방법\\t(?:양식|서식)\\t비고");
    private static final Pattern NUMBER = Pattern.compile("^\\d{1,3}[.)]\\h*");
    private static final Pattern METHOD = Pattern.compile("\\t((?:전자|일반|온라인|오프라인)서식,?|-)"
            + "\\t((?:붙임|별지|별첨|서식|양식)\\h*\\d+(?:-\\d+)?|-)(?:\\t|$)");
    private static final Pattern SCOPE = Pattern.compile("^[(（](공통|필수|해당|해당\\h*시|선택)[)）]\\h*");
    private static final Pattern END = Pattern.compile("^(?:$|-\\h*\\d+\\h*-|[□■◦○●]|[가-하][.)]|\\[파일:)");
    private static final Pattern COMPARISON = Pattern.compile("^[<〈](.+?비교표)[>〉]$");
    private FlatSubmissionTable() {}

    record Result(String remainder, List<SubmissionDocument> documents) {}

    static Result read(String text, String fileName) {
        if (!text.contains("\t")) return new Result(text, List.of());
        String[] lines = text.split("\\R", -1);
        var documents = new ArrayList<SubmissionDocument>();
        var comparisons = new ArrayList<SubmissionDocument>();
        for (int i = 0; i < lines.length; i++) {
            var comparison = COMPARISON.matcher(lines[i].strip());
            if (comparison.matches()) {
                readComparison(lines, i, comparison.group(1), fileName, comparisons);
            }
            if (!header(lines[i])) continue;
            String stage = stage(lines, i);
            int cursor = i + 1, start = cursor;
            while (cursor < lines.length && NUMBER.matcher(lines[cursor]).find()) {
                int end = cursor + 1;
                while (end < lines.length && end - cursor < 16 && !END.matcher(lines[end].strip()).find()
                        && !NUMBER.matcher(lines[end]).find() && !header(lines[end])) {
                    if (lines[end].startsWith("※") && !lines[end].matches("※\\h*(?:필수\\h*)?증빙.*")) break;
                    end++;
                }
                // A tall remarks cell may start one line above its number.
                int next = continuation(lines, cursor, end);
                boolean leadingScope = end < lines.length && NUMBER.matcher(lines[end]).find()
                        && end > cursor + 1 && SCOPE.matcher(lines[end - 1]).find()
                        && hasScope(lines, start, end - 1) && !hasScope(lines, end, end + 1)
                        && hasMethod(lines, end);
                if (leadingScope) end--;
                var row = parse(lines, start, end, stage, fileName);
                if (row != null) {
                    documents.add(row);
                    Arrays.fill(lines, start, end, "");
                }
                start = leadingScope ? end : next;
                cursor = next;
            }
        }
        documents.addAll(comparisons);
        return new Result(String.join("\n", lines), documents);
    }

    private static boolean header(String line) {
        return HEADER.matcher(line.replace(" ", "").strip()).matches();
    }

    // Cross a footer, repeated header or intervening note only for a consecutive
    // number with its own method/format cells. Never absorb the gap into the quote.
    private static int continuation(String[] lines, int current, int end) {
        for (int i = end; i < Math.min(lines.length, end + 12); i++) {
            String line = lines[i].strip();
            if (NUMBER.matcher(line).find()) {
                if (SubmissionListSyntax.follows(lines[current], line) && hasMethod(lines, i)) return i;
                break;
            }
            if (line.isBlank() || header(line) || line.matches("-\\h*\\d+\\h*-|[※*].*")) continue;
            break;
        }
        return lines.length;
    }

    private static boolean hasScope(String[] lines, int start, int end) {
        for (int i = start; i < end; i++) {
            for (String cell : lines[i].split("\\t")) if (SCOPE.matcher(cell.strip()).find()) return true;
        }
        return false;
    }

    private static boolean hasMethod(String[] lines, int start) {
        for (int i = start; i < Math.min(start + 4, lines.length); i++) {
            if (i > start && NUMBER.matcher(lines[i]).find()) break;
            if (METHOD.matcher(lines[i]).find()) return true;
        }
        return false;
    }

    private static String stage(String[] lines, int header) {
        for (int i = header - 1; i >= Math.max(0, header - 36); i--) {
            String line = lines[i].strip();
            if (line.startsWith("[파일:")) break;
            if (!line.matches(".*(?:신청|제출|접수)\\h*서류.*") || line.startsWith("※")) continue;
            String stage = SubmissionDocumentResolver.stage(line, line);
            if (stage != null) return stage;
        }
        return null;
    }

    private static SubmissionDocument parse(String[] lines, int start, int end, String stage, String fileName) {
        String excerpt = String.join("\n", Arrays.copyOfRange(lines, start, end));
        var method = METHOD.matcher(excerpt);
        if (!method.find()) return null;
        String before = excerpt.substring(0, method.start());
        String after = excerpt.substring(method.end());
        var conditions = new ArrayList<String>();
        var remarks = new ArrayList<String>();
        var name = new ArrayList<String>();
        String level = null;
        String how = method.group(1);
        String form = method.group(2);
        for (String line : before.split("\\R")) {
            var scope = SCOPE.matcher(line);
            if (scope.find()) {
                level = level(scope.group(1));
                conditions.add(clean(line));
                continue;
            }
            var parts = NUMBER.matcher(line).replaceFirst("").split("\\t-\\h+", 2);
            name.add(clean(parts[0]));
            if (parts.length == 2) remarks.add(clean(parts[1]));
        }
        for (String line : after.split("\\R")) {
            String value = clean(line);
            if (value.isEmpty() || value.equals("-")) continue;
            if (how.endsWith(",") && value.matches("(?:일반|전자)서식")) {
                how += " " + value;
                continue;
            }
            if (!name.isEmpty() && name.getLast().endsWith(",") && SubmissionDocumentResolver.isDocument(value)) {
                name.add(value);
                continue;
            }
            var scope = SCOPE.matcher(value);
            if (scope.find()) {
                if (level != null) return null;
                level = level(scope.group(1));
            }
            remarks.add(value.replaceFirst("^-\\h+", ""));
        }
        String title = String.join(" ", name);
        if (title.length() < 2 || title.length() > 180 || level == null) return null;
        if (!remarks.isEmpty()) conditions.add(String.join(" ", remarks));
        if (!how.equals("-")) conditions.add(how);
        if (!form.equals("-")) conditions.add(form);
        return new SubmissionDocument(title, null, level, stage, null, source(fileName, "제출서류 표", excerpt),
                List.of(title), conditions, SubmissionDocumentDisplay.formats(excerpt));
    }

    private static String level(String marker) {
        if (marker.startsWith("해당")) return "CONDITIONAL";
        return marker.equals("선택") ? "OPTIONAL" : "MANDATORY";
    }

    private static String clean(String value) {
        return value.strip().replaceAll("\\h+", " ");
    }

    private static RequirementSource source(String fileName, String heading, String quote) {
        return new RequirementSource(fileName == null ? "NOTICE_BODY" : "ATTACHMENT", fileName, heading, null, quote);
    }

    // A row in a comparison applies to the compared groups, not to every applicant.
    private static void readComparison(String[] lines, int start, String heading, String fileName,
                                       List<SubmissionDocument> result) {
        if (start + 1 >= lines.length) return;
        String[] header = lines[start + 1].split("\\t");
        if (header.length < 3 || !header[0].replace(" ", "").equals("구분")) return;
        String scope = clean(heading) + " · " + String.join(" / ", Arrays.copyOfRange(header, 1, header.length));
        for (int i = start + 2; i < Math.min(lines.length, start + 60); i++) {
            if (END.matcher(lines[i]).find() || lines[i].startsWith("<")) break;
            if (!lines[i].matches("제출\\h*서류\\t.+")) continue;
            for (int r = i; r < lines.length; r++) {
                String row = lines[r];
                String[] cells = row.split("\\t");
                int first = r == i ? 1 : 0;
                if (cells.length - first != header.length - 1 || !SubmissionDocumentResolver.isDocument(cells[first])
                        || !Arrays.stream(cells).skip(first).allMatch(cells[first]::equals)) break;
                String title = cells[first];
                result.add(new SubmissionDocument(title, null, "CONDITIONAL", agreementStage(lines, title), scope,
                        source(fileName, clean(heading), row)));
                lines[r] = "";
            }
            break;
        }
    }

    private static String agreementStage(String[] lines, String title) {
        var explicit = Pattern.compile(Pattern.quote(title) + "(?:은|는|을|를)?\\h*협약\\h*시\\h*제출");
        for (String line : lines) if (explicit.matcher(line).find()) return "AGREEMENT";
        return null;
    }
}
