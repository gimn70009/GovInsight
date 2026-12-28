package com.publicmonitor.backend.domain.document.service;

import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/** Physical pages identify evidence. Printed folios are used only for display. */
final class PrintedPageNumbers {
    private static final Pattern FOLIO = Pattern.compile("[-‐‑‒–—―−]\\h*([1-9]\\d{0,3})\\h*[-‐‑‒–—―−]");
    private final Map<String, String> replacements = new HashMap<>();

    PrintedPageNumbers(List<List<String>> pages, boolean converted) {
        int[] numbers = new int[pages.size()];
        var seen = new HashSet<Integer>();
        var repeated = new HashSet<Integer>();
        for (int i = 0; i < numbers.length; i++) {
            var candidates = new HashSet<Integer>();
            for (String text : pages.get(i)) {
                String body = text.strip();
                if (body.isEmpty()) continue;
                read(body.lines().findFirst().orElse(""), candidates);
                int last = Math.max(body.lastIndexOf('\n'), body.lastIndexOf('\r'));
                read(body.substring(last + 1), candidates);
            }
            if (candidates.size() != 1) continue;
            int number = candidates.iterator().next();
            if (!seen.add(number)) repeated.add(number);
            numbers[i] = number;
        }
        // A neighboring printed number must confirm the sequence. Never extrapolate
        // through a cover, a blank section divider, or a new numbering sequence.
        for (int i = 0; i < numbers.length; i++) {
            int number = numbers[i];
            if (number == 0 || number == i + 1 || repeated.contains(number)) continue;
            boolean previous = i > 0 && number > 1 && numbers[i - 1] == number - 1 && !repeated.contains(number - 1);
            boolean next = i + 1 < numbers.length && numbers[i + 1] == number + 1 && !repeated.contains(number + 1);
            if (previous || next) replacements.put((converted ? "변환본 " : "") + (i + 1) + "쪽", number + "쪽");
        }
    }

    private static void read(String line, Set<Integer> candidates) {
        var marker = FOLIO.matcher(line.strip());
        if (marker.matches()) candidates.add(Integer.parseInt(marker.group(1)));
    }

    String display(String location) {
        if (location == null || replacements.isEmpty()) return location;
        int split = location.indexOf(" · ");
        if (split < 0) return replacements.getOrDefault(location, location);
        String printed = replacements.get(location.substring(0, split));
        return printed == null ? location : printed + location.substring(split);
    }
}
