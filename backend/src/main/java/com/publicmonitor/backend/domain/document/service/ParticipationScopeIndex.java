package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.*;
import java.util.*;
import java.util.regex.Pattern;

/** Source positions for display and structural context in new extraction requests. */
final class ParticipationScopeIndex {
    private static final Pattern NUMBERED = Pattern.compile("^(\\d{1,2}(?:[-.]\\d{1,2})*)[.)]?\\s+(.+)$");
    private static final Pattern PUNCTUATED = Pattern.compile("^(\\d{1,2}(?:[-.]\\d{1,2})*)[.)]\\s*(.+)$");
    private static final Pattern JOINED_SUBSECTION = Pattern.compile("^(\\d{1,2}(?:-\\d{1,2})+)[.)]?\\s*([가-힣A-Za-z].+)$");
    private static final Pattern NUMBER_ONLY = Pattern.compile("^\\d{1,2}(?:-\\d{1,2})*[.)]?$");
    private static final Pattern ROMAN = Pattern.compile("^([ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+|[IVX]+)[.)]?\\s+(.+)$");
    private static final Pattern BULLET = Pattern.compile("^[□■]\\s*(.+)$");
    private static final Pattern CONTENT = Pattern.compile("^(?:[□■○◦●•ㅇ]|\\[표\\]).*");
    private static final Pattern TOC_ENTRY = Pattern.compile(".*(?:\\.{2,}|…|·{2,}|\\t\\s*\\d+\\s*$|\\s{2,}\\d+\\s*$).*");
    // Frozen parsing is used only to identify already-paid cache entries.
    private final boolean frozen;
    private final boolean forDisplay;
    private ParticipationScopeIndex displayIndex;
    private AttachmentPageIndex pages;
    void indexPages(AttachmentPageIndex pages) { this.pages = pages; }
    List<RequirementSource> locatePages(List<RequirementSource> originals, List<String> quotes) {
        if (pages == null) return originals;
        return originals.stream().map(source -> pages.locateParticipation(source, quotes)).toList();
    }
    ParticipationScopeIndex() { this(false); }
    ParticipationScopeIndex(boolean frozen) { this(frozen, false); }
    private ParticipationScopeIndex(boolean frozen, boolean forDisplay) {
        this.frozen = frozen;
        this.forDisplay = forDisplay;
    }
    private ParticipationRawSources.ScopedSources compatibility;
    void compatibility(ParticipationRawSources.ScopedSources value) { compatibility = value; }
    ParticipationRawSources.ScopedSources compatibility() { return compatibility; }
    private final Map<RequirementSource, List<Span>> sources = new LinkedHashMap<>();
    private final List<RequirementSource> supplementalSources = new ArrayList<>();
    List<RequirementSource> supplementalSources() { return List.copyOf(supplementalSources); }
    void addSupplemental(RequirementSource source, String recruitment) {
        if (!supplementalSources.contains(source)) supplementalSources.add(source);
        if (recruitment != null && !recruitment.isBlank()) recruitments.put(source, recruitment);
    }

    private final Map<RequirementSource, String> contexts = new LinkedHashMap<>();
    private final Map<RequirementSource, List<com.publicmonitor.backend.domain.document.client.ParticipationRewriteContract.ScopeRegion>> ownership = new LinkedHashMap<>();
    List<com.publicmonitor.backend.domain.document.client.ParticipationRewriteContract.ScopeRegion> scopeRegions(RequirementSource source) {
        return ownership.getOrDefault(source, List.of());
    }
    String owner(List<RequirementSource> evidence, String quote) {
        var labels = new LinkedHashSet<String>();
        for (var source : evidence) labels.addAll(ParticipationScopeOwnership.owners(source.excerpt(), scopeRegions(source), quote));
        return labels.isEmpty() ? null : labels.size() == 1 ? labels.iterator().next() : "적용 범위 확인 필요";
    }
    // Only explicit repeated program headings qualify. Never infer a program from a generic section.
    private static final Pattern PROGRAM = Pattern.compile(
            "(?m)^\\h*[①-⑳](?:-\\d+)?\\h+([^\\r\\n□■\\t]{2,64}?)\\s*[□■]\\h*사업\\h*(?:목적|개요)");
    private final Map<RequirementSource, Set<String>> numberedPrograms = new HashMap<>();

    private static final Pattern PROGRAM_NAME = Pattern.compile(
            "(?m)^\\h*[□■]\\h*사업\\h*명\\h*[:：]\\h*([^\\r\\n\\t]{2,60})$");
    private final Map<RequirementSource, String> filePrograms = new HashMap<>();
    private final Set<String> namedPrograms = new HashSet<>();

    String explicitProgram(List<RequirementSource> originals, List<String> quotes) {
        var labels = new HashSet<String>();
        for (var source : originals) {
            if (quotes.stream().noneMatch(source.excerpt()::contains)) continue;
            var numbered = numberedPrograms.getOrDefault(source, Set.of());
            labels.addAll(numbered);
            if (numbered.isEmpty() && namedPrograms.size() > 1 && filePrograms.containsKey(source))
                labels.add(filePrograms.get(source));
        }
        return labels.size() == 1 ? labels.iterator().next() : null;
    }

    private final Map<RequirementSource, String> documentNames = new LinkedHashMap<>();
    private final Map<RequirementSource, List<String>> outlines = new HashMap<>();
    List<String> outline(RequirementSource source) { return outlines.getOrDefault(source, List.of()); }
    String documentName(RequirementSource source) { return documentNames.getOrDefault(source, source.attachmentName()); }
    private final Map<RequirementSource, String> recruitments = new LinkedHashMap<>();
    private final Map<RequirementSource, Set<String>> originalContexts = new LinkedHashMap<>();

    record Line(String text, int from, int to) {}
    record Span(int from, int to, List<String> labels) {}
    record Heading(int level, String title) {}

    void addDocument(String document, List<ParticipationRule> rules) {
        String first = document.lines().findFirst().orElse("").strip();
        if (first.startsWith("[파일:") && first.endsWith("]")) {
            // Filenames may themselves contain [붙임], [공고문], etc.
            String name = first.substring(4, first.length() - 1).strip();
            rules.forEach(rule -> rule.sources().forEach(source -> documentNames.put(source, name)));
        }
        // Keep paid request identities unchanged; repair physical-line headings only for presentation.
        if (!forDisplay) {
            if (displayIndex == null) displayIndex = new ParticipationScopeIndex(frozen, true);
            displayIndex.addDocument(document, rules);
            if (!frozen && !rules.isEmpty()) {
                var original = originalDocument(document);
                var names = PROGRAM_NAME.matcher(original).results().map(m -> m.group(1).strip()).distinct().limit(2).toList();
                if (names.size() == 1 && !generic(names.getFirst()) && !ParticipationContextLabels.description(names.getFirst())) {
                    String name = names.getFirst();
                    for (var rule : rules) for (var source : rule.sources()) {
                        if (source.attachmentName() == null) continue;
                        filePrograms.put(source, name);
                        namedPrograms.add(name);
                    }
                }
                var outline = ParticipationProgramOutline.extract(original);
                for (var rule : rules) for (var source : rule.sources())
                    outlines.merge(source, outline, (a, b) -> a.equals(b) ? a : List.of());
            }
        }
        var lines = lines(document);
        var stack = new TreeMap<Integer, String>();
        var spans = new ArrayList<Span>();
        boolean table = false;
        boolean contents = false;
        int skipTitle = -1;
        for (int i = 0; i < lines.size(); i++) {
            var line = lines.get(i);
            String text = forDisplay ? displayTitle(line.text()) : line.text().strip();
            if (text.startsWith("[파일:") || (forDisplay && text.equals("[문서 전체 텍스트 추출]"))) {
                stack.clear(); contents = false; table = false; skipTitle = -1;
            }
            if (text.replaceAll("\\s+", "").matches("(?:목차|차례)")) {
                contents = true;
                stack.clear();
            }
            if (text.equals("[표]")) table = true;
            if (!table && i != skipTitle && !text.startsWith("[파일:")) {
                Heading heading = forDisplay ? displayHeading(text, lines, i) : heading(text);
                if (heading == null && NUMBER_ONLY.matcher(text).matches() && i + 1 < lines.size()) {
                    String title = forDisplay ? displayTitle(lines.get(i + 1).text()) : lines.get(i + 1).text().strip();
                    if ((standaloneTitle(title) || (forDisplay && title(title) && followingSection(lines, i + 2))) && hasContent(lines, i + 2)) {
                        heading = numbered(text.replaceFirst("[.)]$", ""), title);
                        skipTitle = i + 1;
                    }
                }
                if (forDisplay && heading != null && (fragmentTitle(heading.title())
                        || ParticipationContextLabels.description(heading.title())
                        || administrativeHeading(heading.title()))) heading = null;
                boolean contentsPage = contents && text.matches(".*\\s\\d+\\s*$");
                if (contents && heading != null && !contentsPage && !TOC_ENTRY.matcher(text).matches() && hasContent(lines, i + 1))
                    contents = false;
                if (!contents && heading != null && !TOC_ENTRY.matcher(text).matches()) {
                    // Documents often restart section numbering inside each program.
                    // A numbered subsection ends a preceding inline track, but keeps its enclosing program.
                    if (!frozen && isGeneric(heading.title()) && heading.level() > 1 && heading.level() < 100)
                        stack.tailMap(heading.level(), true).clear();
                    if (forDisplay && heading.level() == 2)
                        stack.entrySet().removeIf(entry -> entry.getKey() < 2 && common(entry.getValue()));
                    int level = isGeneric(heading.title()) ? 1000 : heading.level();
                    stack.tailMap(level, true).clear();
                    stack.put(level, isGeneric(heading.title()) ? "" : heading.title());
                }
                if (!contents && heading == null && common(text)) stack.put(100, "공통");
                else if (!contents && heading == null && !TOC_ENTRY.matcher(text).matches() && standaloneTitle(text) && !isGeneric(text)
                        && hasContent(lines, i + 1) && (!forDisplay || (!fragmentTitle(text)
                        && !ParticipationContextLabels.description(text) && followingSection(lines, i + 1)))) {
                    int level = text.matches(".*(?:형|트랙)$") ? 100 : 1;
                    stack.tailMap(level, true).clear();
                    stack.put(level, cleanTitle(text));
                }
            }
            spans.add(new Span(line.from(), line.to(), labels(stack)));
            if (text.equals("[/표]")) table = false;
        }
        String recruitment = ParticipationRecruitmentContext.from(document);
        if (!forDisplay && !frozen && !rules.isEmpty()) {
            String file = rules.stream().flatMap(rule -> rule.sources().stream()).findFirst()
                    .map(RequirementSource::attachmentName).orElse(null);
            for (var source : ParticipationReferencedSources.collect(document, file)) {
                supplementalSources.add(source);
                if (!recruitment.isBlank()) recruitments.put(source, recruitment);
            }
        }
        var programs = new TreeMap<Integer, String>();
        if (!frozen && !forDisplay) {
            var matcher = PROGRAM.matcher(document);
            while (matcher.find()) programs.put(matcher.start(), matcher.group(1).strip());
        }
        var parentSections = parentSections(document);
        var ownedRegions = ParticipationScopeOwnership.scan(document);
        String recruitmentDocument = forDisplay ? originalDocument(document) : document;
        int cursor = 0;
        for (var rule : rules) for (var source : rule.sources()) {
            String excerpt = source.excerpt();
            int start = document.indexOf(excerpt, cursor);
            if (start < 0) continue;
            if (programs.size() >= 2 && excerpt.stripLeading().matches("(?s)^[□■]\\h*(?:지원|참여|신청)\\h*(?:대상|자격).*")) {
                var heading = programs.floorEntry(start);
                if (heading != null && programs.subMap(heading.getKey(), false, start + excerpt.length(), false).isEmpty()
                        && !document.substring(heading.getKey(), start).matches("(?s).*\\R\\h*(?:공통\\s*사항|[①-⑳]\\h+).*")) {
                    numberedPrograms.computeIfAbsent(source, ignored -> new HashSet<>()).add(heading.getValue());
                }
            }
            var localOwners = ParticipationScopeOwnership.local(ownedRegions, excerpt, start);
            var previousOwners = ownership.get(source);
            if (previousOwners == null) ownership.put(source, localOwners);
            else if (!previousOwners.equals(localOwners)) {
                var combined = new ArrayList<>(previousOwners);
                combined.addAll(localOwners);
                if (previousOwners.isEmpty() || localOwners.isEmpty())
                    combined.add(new com.publicmonitor.backend.domain.document.client.ParticipationRewriteContract.ScopeRegion(
                            0, excerpt.codePointCount(0, excerpt.length()), "적용 범위 확인 필요"));
                ownership.put(source, combined.stream().distinct().toList());
            }
            // Raw blocks start at line boundaries. Index their preceding headings once per document.
            String parent = parentSections.get(start);
            if (parent == null) parent = parentSection(document.substring(0, start));
            if (!parent.isBlank()) originalContexts.computeIfAbsent(source, ignored -> new LinkedHashSet<>()).add(parent);
            if (secondaryBuyer(recruitmentDocument, parent)) parent += "\n[별도 참여 역할] 구매기관";
            contexts.put(source, parent);
            if (!recruitment.isBlank()) recruitments.put(source, recruitment);
            int end = start + excerpt.length();
            var local = sources.computeIfAbsent(source, ignored -> new ArrayList<>());
            for (var span : spans) if (span.to() > start && span.from() < end) {
                local.add(new Span(Math.max(0, span.from() - start), Math.min(excerpt.length(), span.to() - start), span.labels()));
                if (!span.labels().isEmpty()) originalContexts.computeIfAbsent(source, ignored -> new LinkedHashSet<>())
                        .add(String.join(" · ", span.labels()));
            }
            cursor = end;
        }
    }

    String recruitmentContext(RequirementSource source) {
        return recruitments.getOrDefault(source, "");
    }

    String context(List<RequirementSource> evidence) {
        return evidence.stream().map(contexts::get).filter(Objects::nonNull).filter(s -> !s.isBlank())
                .distinct().collect(java.util.stream.Collectors.joining(" / "));
    }

    String originalContexts(List<RequirementSource> evidence) {
        return evidence.stream().map(originalContexts::get).filter(Objects::nonNull).flatMap(Set::stream)
                .distinct().collect(java.util.stream.Collectors.joining(" / "));
    }

    String displayContext(List<RequirementSource> evidence) {
        return displayIndex == null ? context(evidence) : displayIndex.context(evidence);
    }

    private static String originalDocument(String document) {
        String marker = "[문서 전체 텍스트 추출]";
        int start = document.indexOf(marker);
        return start < 0 ? document : document.substring(start + marker.length()).stripLeading();
    }

    private static boolean secondaryBuyer(String document, String parent) {
        if (!Pattern.compile("구매\\s*기관.*(?:현황|신청|참여)").matcher(parent).find()) return false;
        String introduction = document.substring(0, Math.min(document.length(), 600)).replaceAll("\\s+", "");
        if (introduction.matches(".*구매기관.{0,20}모집.*")) return false;
        return introduction.matches(".*(?:기업|제품).{0,60}(?:판로|납품).{0,30}지원.*");
    }

    private static final Pattern LINE_BREAK = Pattern.compile("\\R");
    private static final Pattern PARENT_NUMBER = Pattern.compile("[0-9]{1,2}");
    private static final Pattern PARENT_HEADING = Pattern.compile("^[0-9]{1,2}[.)]?\\s+([가-힣].*)$");
    private static final Pattern PARENT_TITLE = Pattern.compile(".*(?:개요|자격|대상|안내|신청|요건|절차|내용|과제|프로그램|제외대상)$");
    private static final Pattern PARENT_INVALID = Pattern.compile(".*[0-9%:：].*");

    private Map<Integer, String> parentSections(String document) {
        var result = new HashMap<Integer, String>();
        result.put(0, "");
        String current = "", previous = "";
        int from = 0;
        var breaks = LINE_BREAK.matcher(document);
        while (breaks.find()) {
            String line = document.substring(from, breaks.start()).strip();
            current = parentAfterLine(current, previous, line);
            result.put(breaks.end(), current);
            previous = line;
            from = breaks.end();
        }
        if (from < document.length())
            current = parentAfterLine(current, previous, document.substring(from).strip());
        result.put(document.length(), current);
        return result;
    }

    private String parentSection(String prefix) {
        String current = "", previous = "";
        for (String raw : LINE_BREAK.split(prefix)) {
            String line = raw.strip();
            current = parentAfterLine(current, previous, line);
            previous = line;
        }
        return current;
    }

    private String parentAfterLine(String current, String previous, String line) {
        // A standalone number gains a title only after the next line is present in the prefix.
        if (PARENT_NUMBER.matcher(previous).matches()) current = parentTitle(current, line);
        if (line.startsWith("[파일:") || (forDisplay && line.equals("[문서 전체 텍스트 추출]"))) return "";
        if (!frozen) {
            var subsection = JOINED_SUBSECTION.matcher(line);
            if (subsection.matches() && generic(subsection.group(2)))
                return subsection.group(2).replaceAll("\\s+", " ").strip();
        }
        var heading = PARENT_HEADING.matcher(line);
        return heading.matches() ? parentTitle(current, heading.group(1).strip()) : current;
    }

    private static String parentTitle(String current, String title) {
        return title.length() <= 60 && !PARENT_INVALID.matcher(title).matches()
                && PARENT_TITLE.matcher(title).matches() ? title.replaceAll("\\s+", " ") : current;
    }

    private boolean isGeneric(String title) {
        return generic(title) || (forDisplay && displayGeneric(title));
    }

    private static boolean displayGeneric(String title) {
        String key = title.replaceAll("\\s+", "").replaceAll("[:：]$", "");
        if (ParticipationContextLabels.typeHeading(key)) return true;
        return key.matches("지원|운영비지원|사업비지원|신청자격|사업신청자격|지원(?:내용|조건|내용및조건|내용및지원조건|과제)|유의사항|사업별지원계획");
    }

    private static String displayTitle(String text) { return text.replaceAll("\\s+", " ").strip(); }

    private static boolean followingSection(List<Line> lines, int start) {
        for (int i = start; i < Math.min(start + 3, lines.size()); i++) {
            String text = displayTitle(lines.get(i).text());
            if (text.isBlank()) continue;
            if (text.matches("^[①-⑳❶-❿].*") && i + 1 < lines.size()) {
                String next = displayTitle(lines.get(i + 1).text());
                return next.matches("^[□■]\\s*(?:사업\\s*개요|지원\\s*대상|신청\\s*자격).*");
            }
            var numbered = PUNCTUATED.matcher(text);
            if (!numbered.matches()) numbered = NUMBERED.matcher(text);
            if (numbered.matches() && generic(numbered.group(2))) return true;
            return text.matches("^[□■]\\s*(?:사업\\s*개요|지원\\s*대상|신청\\s*자격).*");
        }
        return false;
    }

    private static Heading displayHeading(String text, List<Line> lines, int index) {
        var circled = Pattern.compile("^[①-⑳❶-❿]\\s*(.+)$").matcher(text);
        if (circled.matches() && title(circled.group(1)) && followingSection(lines, index + 1))
            return new Heading(2, circled.group(1).strip());
        for (var pattern : List.of(PUNCTUATED, NUMBERED, JOINED_SUBSECTION)) {
            var number = pattern.matcher(text);
            if (number.matches() && title(number.group(2)) && followingSection(lines, index + 1))
                return numbered(number.group(1), number.group(2));
        }
        return heading(text);
    }

    String displayScope(List<RequirementSource> evidence, String quote) {
        return displayIndex == null ? scope(evidence, quote) : displayIndex.scope(evidence, quote);
    }

    private static boolean fragmentTitle(String title) {
        return title.replaceAll("\\s+", "").matches(
                "(?:는|은|를|을|의)(?:사업|지원|자금|프로그램|프로젝트|패키지|트랙|유형|부문|과정)");
    }

    String scope(List<RequirementSource> evidence, String quote) {
        var labels = new LinkedHashSet<String>();
        boolean unknown = false;
        for (var source : evidence) {
            var spans = sources.get(source);
            if (spans == null) { unknown = true; continue; }
            for (var match : quotePositions(source.excerpt(), quote)) {
                for (var span : spans) if (span.to() > match.from() && span.from() < match.to()) {
                    if (span.labels().isEmpty()) unknown = true;
                    else labels.add(String.join(" · ", span.labels()));
                }
            }
        }
        if (labels.isEmpty()) return null;
        if (unknown) labels.add("적용 범위 확인 필요");
        return String.join(" / ", labels);
    }

    private static List<Span> quotePositions(String source, String quote) {
        var normalized = new StringBuilder();
        var offsets = new ArrayList<Integer>();
        for (int i = 0; i < source.length(); i++) if (" \t\n\r\f\u000B".indexOf(source.charAt(i)) < 0) {
            normalized.append(source.charAt(i));
            offsets.add(i);
        }
        String target = quote.replaceAll("\\s+", "");
        var result = new ArrayList<Span>();
        if (target.isEmpty()) return result;
        for (int from = normalized.indexOf(target); from >= 0; from = normalized.indexOf(target, from + 1))
            result.add(new Span(offsets.get(from), offsets.get(from + target.length() - 1) + 1, List.of()));
        return result;
    }

    private static List<Line> lines(String document) {
        var result = new ArrayList<Line>();
        int offset = 0;
        for (String line : document.split("(?<=\\n)", -1)) {
            result.add(new Line(line, offset, offset + line.length()));
            offset += line.length();
        }
        return result;
    }

    private static Heading heading(String line) {
        var roman = ROMAN.matcher(line);
        if (roman.matches() && title(roman.group(2))) return new Heading(0, cleanTitle(roman.group(2)));
        var punctuated = PUNCTUATED.matcher(line);
        if (punctuated.matches() && standaloneTitle(punctuated.group(2))) return numbered(punctuated.group(1), punctuated.group(2));
        var numbered = NUMBERED.matcher(line);
        if (numbered.matches() && standaloneTitle(numbered.group(2))) return numbered(numbered.group(1), numbered.group(2));
        var joined = JOINED_SUBSECTION.matcher(line);
        if (joined.matches() && standaloneTitle(joined.group(2))) return numbered(joined.group(1), joined.group(2));
        var bullet = BULLET.matcher(line);
        if (bullet.matches() && standaloneTitle(bullet.group(1)) && !generic(bullet.group(1)))
            return new Heading(100, common(bullet.group(1)) ? "공통" : cleanTitle(bullet.group(1)));
        return null;
    }

    private static Heading numbered(String number, String title) {
        int level = number.split("[-.]").length;
        return new Heading(level, common(title) ? "공통" : cleanTitle(title));
    }

    private static String cleanTitle(String value) { return value.split("\\t", 2)[0].strip(); }

    private static boolean title(String value) {
        String title = cleanTitle(value);
        return title.length() <= 70 && !title.matches(".*(?:기업|기관)$")
                && !title.matches("^(?:업력|매출액?|특허)\\s*[0-9].*") && title.matches(".*[가-힣A-Za-z].*") && !title.matches("^[\\[□■○◦●•*※].*")
                && !title.matches(".*(?:[:：]|합니다|됩니다|한다|한다\\.|이다|이상|이하|이내|미만|초과|기업은|기관은|신청가능|신청할|보유한|해당하는|\\.\\s*$).*");
    }

    private static boolean standaloneTitle(String value) {
        if (!title(value)) return false;
        String title = cleanTitle(value);
        return generic(title) || common(title)
                || title.matches(".*(?:자금|사업|프로그램|프로젝트|패키지|트랙|유형|부문|과정|형|지원|육성|조성)$")
                || title.matches(".*(?:형|트랙|유형)\\)$")
                || title.matches(".*[가-힣A-Za-z]\\s*\\d+\\+?$");
    }

    private static boolean hasContent(List<Line> lines, int start) {
        for (int i = start; i < Math.min(lines.size(), start + 7); i++) {
            String next = lines.get(i).text().strip();
            if (CONTENT.matcher(next).matches()) return true;
            var numbered = NUMBERED.matcher(next);
            if (numbered.matches() && !numbered.group(1).contains("-") && !numbered.group(1).contains(".")) return false;
            if (NUMBER_ONLY.matcher(next).matches() && !next.contains("-")) {
                if (i + 1 < lines.size() && generic(lines.get(i + 1).text().strip())) continue;
                return false;
            }
            if (next.matches(".*(?:신청|지원|참여).*(?:기업|대상|요건|자격).*")) return true;
        }
        return false;
    }

    static boolean administrativeHeading(String value) {
        return value.strip().matches("^(?:\\((?:제출서류|신청방법|접수방법|유의사항|평가방법)\\)|(?:제출서류|신청방법|접수방법|유의사항|평가방법)(?:\\s|[:：]|$)).*");
    }

    static boolean generic(String title) {
        String value = title.replaceAll("\\s+", "").replaceAll("[:：]$", "");
        return value.matches("(?:사업|모집|지원|공고)?(?:개요|목적|내용|규모|기간|절차|일정|대상|대상및조건|조건|신청자격|신청요건|신청대상|추진목적|추진체계|유의사항|제출서류|평가기준|선정기준|문의처|문의|근거법령|관련법령|신청방법|접수방법)")
                || value.matches("(?:신청|지원|참여|모집)(?:자격|대상|요건|조건)|필수(?:요건|조건)|우대(?:사항|조건|항목)?|가점(?:사항|항목)?")
                || value.contains("운용요령") || value.contains("시행령") || value.contains("시행규칙");
    }

    private static boolean common(String title) {
        return title.replaceAll("\\s+", "").matches("(?:공통|공통사항|공통요건|공통신청자격|공통적용사항|전체공통|전체공통사항)");
    }

    private static List<String> labels(SortedMap<Integer, String> stack) {
        return stack.values().stream().filter(value -> !value.isBlank()).distinct().toList();
    }
}
