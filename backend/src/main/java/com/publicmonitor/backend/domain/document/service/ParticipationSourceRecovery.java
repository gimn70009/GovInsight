package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.client.ParticipationRewriteContract.Source;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.*;
import java.util.*;
import java.util.regex.Pattern;

/** Recover bounded, verbatim applicant clauses. A rejected paraphrase never becomes verified. */
final class ParticipationSourceRecovery {
    private static final Pattern TARGET = Pattern.compile(
            "(?m)^\\h*[□■]\\h*(?:참여|신청|지원)\\h*대상\\h*$");
    private static final Pattern ROLE = Pattern.compile(
            "(?m)^\\h*[ㅇ○◦●•]\\h*\\((?:[^()\\r\\n]{0,12})?(?:대표\\h*요건|팀\\h*구성(?:인원)?|팀빌딩|트랙별\\h*지원)\\)");
    private static final Pattern RECOMMEND = Pattern.compile(
            "(?m)^\\h*[□■]\\h*(?:신청\\h*[(（]추천[)）]|추천|포상)\\h*(?:자격|대상)\\h*$");
    private static final Pattern RETRY = Pattern.compile("(?m)^\\h*[□■]\\h*재포상\\h*금지[^\\r\\n]*");
    private static final Pattern END = Pattern.compile(
            "(?m)^\\h*(?:[□■《<]|\\[표]|\\[PDF |\\[문서 전체|\\d{1,2}[.)]\\h+|-[ ]*\\d+[ ]*-$)");
    private static final Pattern BULLET = Pattern.compile("(?m)^\\h*[ㅇ○◦●•]\\h*\\(");
    private static final Pattern INDEX = Pattern.compile("[①-⑳➀-➉]");
    private static final Pattern ELIGIBLE = Pattern.compile(
            "(?m)^\\h*[□■]\\h*\\(?참가\\h*대상\\)?[^\\r\\n]*");
    private static final Pattern CONSORTIUM = Pattern.compile(
            "(?m)^\\h*[□■]\\h*지원\\h*대상\\h*[:：]\\h*[^\\r\\n]{2,65}컨소시엄\\h*$");
    private final ParticipationRewriteProjection.Input input;
    private final Map<String, List<ParticipationCriterionEntry>> entries;
    private final List<ParticipationRule> rules;
    private final Set<String> seen = new HashSet<>();

    private ParticipationSourceRecovery(ParticipationRewriteProjection.Input input,
            Map<String, List<ParticipationCriterionEntry>> entries, List<ParticipationRule> rules) {
        this.input = input;
        this.entries = entries;
        this.rules = rules;
    }

    static void supplement(ParticipationRewriteProjection.Input input, List<Source> selected,
                           Map<String, List<ParticipationCriterionEntry>> entries, List<ParticipationRule> rules) {
        var recovery = new ParticipationSourceRecovery(input, entries, rules);
        for (var source : selected) {
            if (ParticipationRecruitmentScope.referenceOnly(input, List.of(source.id()))) continue;
            recovery.recover(source);
        }
    }

    private void recover(Source source) {
        var originals = input.evidence().get(source.id());
        if (source.groupLabel() != null && source.groupLabel().contains("[참고 규정]")) return;
        var existing = entries.values().stream().flatMap(List::stream)
                .filter(e -> e.rule().sources().stream().anyMatch(s -> originals.stream().anyMatch(o ->
                        Objects.equals(o.attachmentName(), s.attachmentName()) && o.excerpt().equals(s.excerpt()))))
                .toList();
        for (var entry : existing) {
            if (!"REVIEW_REQUIRED".equals(entry.displayStatus()) || !"BASIC".equals(entry.rule().section())
                    || entry.supportingQuotes().isEmpty()) continue;
            String quote = entry.supportingQuotes().getFirst();
            if (!source.excerpt().contains(quote) || quote.isBlank()) continue;
            if (!quote.contains("⏎") && !wholeLines(source.excerpt(), quote)) continue;
            if (quote.matches("(?s)^[□■]\\h*\\(?지원\\h*대상\\)?.*매출액.*(?:초과|미만|이상|이하).*")
                    && !quote.contains("\n") && quote.length() < 180) {
                var notes = entry.supportingQuotes().stream().skip(1).filter(source.excerpt()::contains)
                        .filter(note -> !quote.contains(note) && note.length() <= 240 && !note.contains("\t"))
                        .map(String::strip).distinct().toList();
                add(source, quote, "REVENUE", "BASIC", strip(quote).replaceFirst("^\\(지원\\h*대상\\)\\h*", ""), notes);
            } else if (quote.matches("[-◦○•]?\\h*컨소시엄\\h*구성\\h*필수.*\\d+\\h*개[社사].*")) {
                add(source, quote, "BUSINESS_FORM", "BASIC", strip(quote).replace("개社", "개사"), List.of());
            } else if (quote.matches("(?s)^[-◦○•]?\\h*\\(참여\\h*대학\\).*국내\\h*대학\\R①.*")) {
                var parts = quote.split("\\R", 2);
                add(source, quote, "BUSINESS_FORM", "BASIC", strip(parts[0]), List.of(parts[1]));
            } else if (quote.contains("⏎") && quote.matches("(?s).*다음.{0,18}하나에 해당.*①.*②.*")) {
                restoreAlternatives(existing, quote);
            }
        }
        String text = source.excerpt();
        var participant = ELIGIBLE.matcher(text);
        if (participant.find()) {
            preserveTrackRestriction(existing, participant.group().strip());
            blocks(source, ROLE, true, "BASIC");
        }
        blocks(source, RECOMMEND, false, "BASIC");
        blocks(source, RETRY, false, "EXCLUSION");
        var targets = TARGET.matcher(text);
        while (targets.find()) {
            String quote = section(text, targets.start(), targets.end(), false);
            if (INDEX.matcher(quote).results().limit(2).count() < 2 || !quote.contains("참여")) continue;
            var options = new ArrayList<String>();
            for (String line : quote.lines().skip(1).map(String::strip).toList()) {
                if (line.isEmpty() || line.equals("ㅇ")) continue;
                if (!options.isEmpty() && options.getLast().matches("[가-힣]{1,6}") && INDEX.matcher(line).lookingAt())
                    line = options.removeLast() + " " + line;
                options.add(line);
            }
            if (options.stream().anyMatch(l -> l.matches(".*(?:신청|참여|구성).*")))
                add(source, quote, "BUSINESS_FORM", "BASIC", "참여 가능한 대상과 구성 방식은 다음과 같습니다.", options);
        }
        var joint = CONSORTIUM.matcher(text);
        while (joint.find()) {
            String quote = joint.group().strip();
            if (rules.stream().noneMatch(r -> "BASIC".equals(r.section()) && r.text().contains("컨소시엄")
                    && r.sources().stream().anyMatch(s -> s.excerpt().replaceAll("\\s+", "")
                        .contains(quote.replaceAll("\\s+", "")))))
                add(source, quote, "BUSINESS_FORM", "BASIC", strip(quote), List.of());
        }
    }

    private static boolean wholeLines(String text, String quote) {
        int start = text.indexOf(quote);
        int end = start + quote.length();
        return (start == 0 || text.substring(text.lastIndexOf('\n', start - 1) + 1, start).isBlank())
                && (end == text.length() || text.substring(end).lines().findFirst().orElse("").isBlank());
    }

    private void preserveTrackRestriction(List<ParticipationCriterionEntry> existing, String quote) {
        if (quote.length() > 240 || !quote.matches(".*트랙\\h*구분\\h*없이.*트랙\\h*\\d+\\h*참가\\h*제한.*")) return;
        for (var entry : existing) {
            var old = entry.rule();
            if (!"VERIFIED".equals(entry.displayStatus()) || !entry.supportingQuotes().contains(quote)
                    || !old.section().equals("BASIC") || !old.text().contains("대표")
                    || quote.contains("대표") || !old.details().isEmpty()) continue;
            // A general admission clause cannot impose a track's representative criteria on everyone.
            replace(entry, new ParticipationRule(old.section(), old.label(), strip(quote), old.scope(),
                    old.audience(), old.details(), old.exceptions(), old.guidance(), old.outcomes(), old.sources()));
        }
    }

    private void restoreAlternatives(List<ParticipationCriterionEntry> existing, String quote) {
        if (quote.indexOf('①') < quote.indexOf("하나에 해당")) return;
        var options = Arrays.stream(quote.substring(quote.indexOf('①')).split("\\h*⏎\\h*")).toList();
        if (options.isEmpty() || options.size() > 16 || !options.getFirst().startsWith("①")
                || options.stream().anyMatch(o -> !o.matches("^[①-⑳*※].{1,239}"))) return;
        for (var parent : existing) {
            if (!"VERIFIED".equals(parent.displayStatus()) || !parent.supportingQuotes().contains(quote)
                    || !parent.rule().text().contains("하나") || !parent.rule().section().equals("BASIC")
                    || parent.rule().details().size() >= options.size()) continue;
            var old = parent.rule();
            var full = new ParticipationRule(old.section(), old.label(), old.text(), old.scope(), old.audience(),
                    options, old.exceptions(), old.guidance(), old.outcomes(), old.sources());
            replace(parent, full);
        }
    }

    private void replace(ParticipationCriterionEntry parent, ParticipationRule full) {
        for (var row : entries.values()) {
            int index = row.indexOf(parent);
            if (index >= 0) row.set(index, new ParticipationCriterionEntry(full, parent.context(),
                    parent.relation(), parent.relatedCriteria(), "VERIFIED", parent.supportingQuotes()));
        }
        int index = rules.indexOf(parent.rule());
        if (index >= 0) rules.set(index, full);
    }

    private void blocks(Source source, Pattern pattern, boolean oneBullet, String kind) {
        var matcher = pattern.matcher(source.excerpt());
        while (matcher.find()) {
            String quote = section(source.excerpt(), matcher.start(), matcher.end(), oneBullet);
            var lines = quote.lines().map(String::strip).filter(l -> !l.isEmpty()).toList();
            if (!oneBullet && lines.size() == 1) continue;
            if (oneBullet && lines.size() == 1 && strip(lines.getFirst()).matches("\\([^()]+\\)")) continue;
            String title = strip(lines.getFirst());
            if (pattern == RECOMMEND) title = "신청 또는 추천 대상은 다음과 같습니다.";
            add(source, quote, "BUSINESS_FORM", kind, title,
                    lines.stream().skip(1).map(ParticipationSourceRecovery::strip).toList());
        }
    }

    private static String section(String text, int start, int after, boolean oneBullet) {
        var end = END.matcher(text);
        int stop = end.find(after) ? end.start() : text.length();
        var next = BULLET.matcher(text);
        if (oneBullet && next.find(after)) stop = Math.min(stop, next.start());
        return text.substring(start, stop).strip();
    }

    private static String strip(String value) {
        return value.replaceFirst("^[□■ㅇ○◦●•-]\\h*", "").strip();
    }

    private void add(Source source, String quote, String code, String section, String text, List<String> details) {
        if (quote.length() > 600 || quote.contains("\t") || text.isBlank() || text.length() > 240
                || details.size() > 16 || details.stream().anyMatch(d -> d.isBlank() || d.length() > 240)) return;
        var originals = input.evidence().get(source.id()).stream().filter(o -> o.excerpt().contains(quote)).toList();
        if (originals.isEmpty()) return;
        String scope = input.scopes() == null ? null : input.scopes().owner(originals, quote);
        if (scope == null && input.scopes() != null) scope = input.scopes().explicitProgram(originals, List.of(quote));
        if ("적용 범위 확인 필요".equals(scope)) return;
        for (var row : entries.values()) for (var entry : row)
            if ("VERIFIED".equals(entry.displayStatus()) && entry.supportingQuotes().stream().anyMatch(q -> q.contains(quote))
                    && originals.stream().anyMatch(o -> entry.rule().sources().stream().anyMatch(s ->
                        Objects.equals(o.attachmentName(), s.attachmentName()) && o.excerpt().equals(s.excerpt())))) return;
        String key = scope + "|" + quote.replaceAll("\\s+", "");
        if (!seen.add(key)) return;
        var quotes = new ArrayList<String>();
        quotes.add(quote);
        if ("REVENUE".equals(code)) quotes.addAll(details);
        var sources = input.scopes() == null ? originals : input.scopes().locatePages(originals, quotes);
        var rule = new ParticipationRule(section, ParticipationFocusCriterion.valueOf(code).label, text,
                scope, null, details, List.of(), List.of(), List.of(), sources);
        entries.computeIfAbsent(code, ignored -> new ArrayList<>()).add(
                new ParticipationCriterionEntry(rule, null, null, List.of(), "VERIFIED", quotes));
        rules.add(rule);
    }
}
