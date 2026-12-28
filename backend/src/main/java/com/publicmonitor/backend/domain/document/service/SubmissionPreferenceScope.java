package com.publicmonitor.backend.domain.document.service;

import java.util.ArrayList;
import java.util.regex.Pattern;

/** Uses the original enclosing section, never a document name, to identify bonus evidence. */
final class SubmissionPreferenceScope {
    static final String CONDITION = "해당 우대·가점을 신청하는 경우";
    private static final Pattern HEADING = Pattern.compile("(?m)^\\s*(?:[□■]|\\d+[.]\\s+)\\s*[^\\n]+");
    private static final Pattern PREFERENCE = Pattern.compile("(?:우대|가점).{0,60}(?:증빙|서류|신청|받고자)");

    static boolean introducesBonus(String line) {
        return line.matches(".*(?:가점|우대).{0,25}(?:받고자|신청하는|신청할|희망).{0,40}(?:증빙|서류).*");
    }

    static String target(String current) {
        if (current == null || current.isBlank() || java.util.Set.of("원문에 명시된 제출 대상", "제출 대상 확인 필요", "참여기업").contains(current)) return CONDITION;
        return current.contains(CONDITION) ? current : current + " / " + CONDITION;
    }

    static boolean contains(String quote, String text) {
        if (quote == null || quote.isBlank() || text == null) return false;
        var positions = new ArrayList<Integer>();
        var compact = new StringBuilder();
        for (int i = 0; i < text.length(); i++) if (!Character.isWhitespace(text.charAt(i))) {
            positions.add(i); compact.append(text.charAt(i));
        }
        String needle = quote.replaceAll("\\s+", "");
        String value = compact.toString();
        boolean found = false;
        for (int index = value.indexOf(needle); index >= 0; index = value.indexOf(needle, index + needle.length())) {
            found = true;
            String before = text.substring(0, positions.get(index));
            var headings = HEADING.matcher(before);
            int start = Math.max(0, before.length() - 1200);
            while (headings.find()) start = headings.start();
            String block = before.substring(start);
            int bonus = block.lastIndexOf("[/표]");
            if (bonus >= 0 && block.substring(bonus).lines().anyMatch(SubmissionPreferenceScope::introducesBonus)) {
                block = block.substring(bonus);
            }
            // A shared heading covering project types AND bonuses is not bonus-only.
            if (Pattern.compile("(?:과제|신청|지원)\\s*유형[^\\n]*우대").matcher(block).find()) return false;
            if (!PREFERENCE.matcher(block).find()) return false;
            int last = Math.max(block.lastIndexOf("우대"), block.lastIndexOf("가점"));
            if (Pattern.compile("(?:공통|모든|전체).{0,15}(?:제출|서류)").matcher(block.substring(last)).find()) return false;
        }
        return found;
    }
}
