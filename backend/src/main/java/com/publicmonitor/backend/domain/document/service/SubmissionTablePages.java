package com.publicmonitor.backend.domain.document.service;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/** Compare complete numbered rows when PDF extraction interleaves adjacent cells. */
final class SubmissionTablePages {
    private static final Pattern ROW = Pattern.compile("^\\h*(\\d{1,4})[.)]?\\h+(.+)$");
    private static final Pattern NUMBER = Pattern.compile("\\d+");
    private static final Pattern TABLE = Pattern.compile("(?ms)^\\[표\\]\\R(.*?)^\\[/표\\]");
    private final Map<String, Set<String>> locations = new HashMap<>();

    private record Row(String number, String letters, List<String> numbers) {
        static Row read(String line) {
            if (line.length() > 2000) return null;
            var match = ROW.matcher(line);
            if (!match.matches()) return null;
            String body = Normalizer.normalize(match.group(2), Normalizer.Form.NFKC);
            var numbers = NUMBER.matcher(body).results().map(m -> m.group()).toList();
            String letters = body.replaceAll("[^가-힣a-zA-Z]", "");
            return letters.length() < 3 ? null : new Row(match.group(1), letters, numbers);
        }

        boolean agrees(Row other, String name) {
            if (!number.equals(other.number) || !numbers.equals(other.numbers)) return false;
            // Preserve the full sequence of name characters, even for short form names.
            int next = 0;
            for (int i = 0; i < other.letters.length() && next < name.length(); i++) {
                if (other.letters.charAt(i) == name.charAt(next)) next++;
            }
            if (name.length() < 2 || next != name.length()) return false;
            // Merged applicability cells are sometimes exported twice in a HWPX row.
            String left = letters.replaceFirst("(해당시필수|해당시)\\1", "$1");
            return sameCharacters(letters, other.letters) || sameCharacters(left, other.letters);
        }

        private static boolean sameCharacters(String left, String right) {
            return left.length() == right.length()
                    && java.util.Arrays.equals(left.chars().sorted().toArray(), right.chars().sorted().toArray());
        }
    }

    private record Entry(String quote, Row row, String name) {}

    SubmissionTablePages(String text, List<List<String>> pages, boolean converted) {
        var byNumber = new HashMap<String, Map<Integer, List<Row>>>();
        for (int i = 0; i < pages.size(); i++) {
            for (String variant : pages.get(i)) {
                for (String line : variant.split("\\R")) {
                    Row row = Row.read(line);
                    if (row != null) byNumber.computeIfAbsent(row.number(), ignored -> new HashMap<>())
                            .computeIfAbsent(i, ignored -> new ArrayList<>()).add(row);
                }
            }
        }
        var tables = TABLE.matcher(text);
        while (tables.find()) {
            String[] lines = tables.group(1).split("\\R");
            if (lines.length < 4 || lines.length > 10000) continue;
            String[] headers = lines[0].split("\t", -1);
            int name = -1;
            for (int i = 1; i < headers.length; i++) {
                if (SubmissionMatrix.compact(headers[i]).matches("제출서류|제출자료|(?:부속)?서류명|제출서류명")) {
                    if (name >= 0) { name = -1; break; }
                    name = i;
                }
            }
            if (name < 0) continue;
            var entries = new ArrayList<Entry>();
            var numbers = new HashSet<String>();
            for (String line : lines) {
                String[] cells = line.split("\t", -1);
                var row = Row.read(line);
                if (row != null && cells.length == headers.length) {
                    if (!numbers.add(row.number())) {
                        entries.clear();
                        break;
                    }
                    entries.add(new Entry(line, row, cells[name].replaceAll("[^가-힣a-zA-Z]", "")));
                }
            }
            var hits = new HashMap<Integer, Set<String>>();
            for (var entry : entries) {
                var candidates = byNumber.get(entry.row.number());
                if (candidates == null) continue;
                candidates.forEach((page, rows) -> {
                    if (rows.stream().anyMatch(row -> entry.row.agrees(row, entry.name))) {
                        hits.computeIfAbsent(page, ignored -> new HashSet<>()).add(entry.quote);
                    }
                });
            }
            for (var entry : entries) {
                hits.forEach((page, matches) -> {
                    if (!matches.contains(entry.quote)) return;
                    var labels = locations.computeIfAbsent(entry.quote, ignored -> new HashSet<>());
                    // Never identify a different export by one familiar form name alone.
                    if (matches.size() >= 3) labels.add((converted ? "변환본 " : "") + (page + 1) + "쪽");
                    else labels.add("");
                });
            }
        }
    }

    String location(String quote) {
        var labels = locations.get(quote);
        return labels != null && labels.size() == 1 && !labels.contains("") ? labels.iterator().next() : null;
    }
}
