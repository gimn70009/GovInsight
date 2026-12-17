package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/** Match visual readings to the role columns parsed from the same HWP attachment. */
final class SubmissionTableReadings {
    private static final Pattern ORIGINAL = Pattern.compile("(?m)^\\[문서 전체 텍스트 추출]\\R");
    private static final Pattern VISUAL = Pattern.compile("^\\[PDF [1-9]\\d*페이지 시각 판독]\\R");
    private static final Pattern SCOPE = Pattern.compile("(?im)^\\h*(?:[□■○◦●•]\\h*)?(?:track\\h*\\d+|트랙\\h*\\d+|유형\\h*\\d+|제?\\d+유형)[^\\r\\n]*");
    private final int boundary;
    private record Table(String heading, String scope, List<String> headers, List<String> roles) {}
    private record Key(Table table, String number, String name, String stage, List<String> otherCells) {}
    private record Row(int tableStart, SubmissionDocument document) {}
    record Pair(SubmissionDocument visual, SubmissionDocument original) {}

    private final Map<Key, List<Row>> rows = new HashMap<>();
    private final Map<SubmissionDocument, String> identifiers = new IdentityHashMap<>();
    private final List<Pair> pairs = new ArrayList<>();

    SubmissionTableReadings(String text, String name) {
        var match = ORIGINAL.matcher(text);
        boundary = name != null && name.matches("(?i).+\\.hwpx?") && VISUAL.matcher(text).lookingAt()
                && match.find() ? match.end() : -1;
    }

    boolean hasReadings() { return boundary >= 0; }

    void register(int start, String context, List<String> headers, List<String> roles, int number, int name,
                  SubmissionObligationColumns columns, List<SubmissionDocument> documents) {
        if (columns == null || columns.leftRole() == null) return;
        String heading = context.strip();
        heading = heading.substring(heading.lastIndexOf('\n') + 1);
        if (heading.equals("[문서 전체 텍스트 추출]") || VISUAL.matcher(heading + "\n").matches()) heading = "";
        var scope = SCOPE.matcher(context);
        String label = "";
        while (scope.find()) label = SubmissionMatrix.compact(scope.group());
        var table = new Table(SubmissionMatrix.compact(heading), label, headers, roles);
        for (var document : documents) {
            String excerpt = document.source().excerpt();
            if (excerpt.contains("\n")) continue;
            var cells = excerpt.split("\t", -1);
            String serial = cells[number].strip().replaceFirst("[.)]$", "");
            identifiers.put(document, ":table:" + start + ":" + serial);
            if (!hasReadings()) continue;
            var other = new ArrayList<String>();
            for (int i = 0; i < cells.length; i++) {
                if (i != number && i != name && !columns.handles(i)) other.add(SubmissionMatrix.compact(cells[i]));
            }
            var key = new Key(table, serial, SubmissionMatrix.compact(cells[name]), document.stage(), other);
            rows.computeIfAbsent(key, ignored -> new ArrayList<>()).add(new Row(start, document));
        }
    }

    List<SubmissionDocument> reconcile(List<SubmissionDocument> documents) {
        var discarded = new IdentityHashMap<SubmissionDocument, Boolean>();
        for (var candidates : rows.values()) {
            // Ambiguous repeats, a missing or unreadable original, and OCR-only rows stay intact.
            if (candidates.size() != 2) continue;
            var first = candidates.getFirst();
            var second = candidates.getLast();
            if (first.tableStart() >= boundary || second.tableStart() < boundary) continue;
            discarded.put(first.document(), true);
            pairs.add(new Pair(first.document(), second.document()));
        }
        return documents.stream().filter(item -> !discarded.containsKey(item)).toList();
    }

    String identifier(SubmissionDocument document) { return identifiers.getOrDefault(document, ""); }
    private record StoredRow(String title, String stage, String level, String target, String excerpt) {
        static StoredRow of(SubmissionDocument item) {
            return new StoredRow(item.title(), item.stage(), item.requirementLevel(), item.appliesTo(),
                    item.source().excerpt());
        }
    }

    /** Reuse the actual saved documents, including their page references and reviewed conditions.
     * Only rewrite the group if every old row is accounted for by the two parsed representations. */
    List<Integer> retainedOrder(List<SubmissionDocument> saved, List<SubmissionDocument> canonical) {
        if (pairs.isEmpty() || saved.size() <= canonical.size()) return List.of();
        var positions = new HashMap<StoredRow, Integer>();
        for (int i = 0; i < saved.size(); i++) {
            if (positions.put(StoredRow.of(saved.get(i)), i) != null) return List.of();
        }
        var order = new ArrayList<Integer>();
        for (var item : canonical) {
            var index = positions.remove(StoredRow.of(item));
            if (index == null) return List.of();
            order.add(index);
        }
        var redundant = new HashSet<StoredRow>();
        for (var pair : pairs) {
            if (!pair.visual().source().excerpt().equals(pair.original().source().excerpt())) {
                redundant.add(StoredRow.of(pair.visual()));
            }
        }
        return redundant.containsAll(positions.keySet()) ? order : List.of();
    }
}
