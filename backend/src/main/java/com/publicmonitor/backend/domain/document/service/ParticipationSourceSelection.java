package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.client.ParticipationRewriteContract.Request;
import com.publicmonitor.backend.domain.document.client.ParticipationRewriteContract.Source;
import com.publicmonitor.backend.domain.document.client.ParticipationRewriteContract.ProgramContext;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.RequirementSource;
import java.util.*;

/** Selects readable alternate exports only after the paid request identity has been established. */
final class ParticipationSourceSelection {
    private static final List<String> FORMATS = List.of("hwpx", "hwp", "docx", "xlsx", "pdf");
    private static final int RAW_BYTE_LIMIT = 8_000;
    private static final String PREFIX = "^[\\h□■○◦●•*\\-]*(?:\\d+(?:-\\d+)*[.)]?\\h*|[가-하][.)]\\h*)?\\(?\\h*";
    private static final String END = "(?=$|[\\s:：)）·ㆍ])";
    // Frozen solely for restoring the source ids of already-paid supplemental statements.
    private static final java.util.regex.Pattern COMPATIBLE_SECTION = java.util.regex.Pattern.compile(PREFIX
            + "(?:(?:신청|지원|참여|모집|입찰참가)\\h*(?:자격|대상|요건|조건)|우대(?:사항|조건|대상|기업)?|가점(?:사항|조건|항목)?)" + END);
    private static final java.util.regex.Pattern APPLICANT_SECTION = java.util.regex.Pattern.compile(PREFIX
            + "(?:사업\\h*)?(?:(?:신청(?:\\h*[(（]추천[)）])?|참여|참가|모집|추천|포상|입찰참가)\\h*(?:자격|대상|요건|조건|제한|제외)|재포상\\h*금지|지원\\h*(?:자격|대상|요건|제한|제외)|우대(?:사항|조건|대상|기업)?|가점(?:사항|조건|항목)?)(?:\\h*에\\h*관한\\h*사항)?" + END);
    private static final java.util.regex.Pattern ROLE_SECTION = java.util.regex.Pattern.compile(
            "^[\\h◦○●•ㅇ*-]*\\((?:공동)?(?:주관|참여|수행|운영)\\h*(?:기관|기업)\\)\\h*\\S");
    private static final java.util.regex.Pattern APPLICANT_RESTRICTION = java.util.regex.Pattern.compile(
            "(?:기관|기업|사업자|신청자|참여자|대표자)[^\\r\\n]{0,120}(?:신청|참여|지원)[^\\r\\n]{0,30}(?:제외|제한|불가)"
            + "|(?:선정|평가|심사|지원|신청|참여)(?:\\s*(?:평가|심사|대상|자격|절차))?\\s*(?:에서|에|이|을|를)?\\s*(?:제외|제한|불가|취소)");
    private final Set<String> fileNames;

    static boolean referenceDocument(String name) {
        if (name == null || name.matches(".*(?:공고|모집).*")) return false;
        return name.replaceAll("\\s+", "").matches(".*(?:(?:비|금)(?:사용|집행|정산)(?:기준|용도|지침)"
                + "|(?:운영|관리)(?:관리|운영)?지침|매뉴얼).*");
    }

    private ParticipationSourceSelection(Set<String> fileNames) { this.fileNames = fileNames; }

    static ParticipationSourceSelection select(ParticipationRewriteProjection.Input input) {
        var groups = new LinkedHashMap<String, Set<String>>();
        for (var sources : input.evidence().values()) for (var source : sources) {
            String name = source.attachmentName();
            if (name == null) continue;
            String key = FORMATS.contains(format(name))
                    ? "document:" + name.substring(0, name.lastIndexOf('.')) : "other:" + name;
            groups.computeIfAbsent(key, ignored -> new LinkedHashSet<>()).add(name);
        }
        var selected = new HashSet<String>();
        for (var names : groups.values()) {
            if (names.stream().map(ParticipationSourceSelection::format).distinct().count() < 2) {
                selected.addAll(names);
                continue;
            }
            String preferred = names.stream().filter(name -> input.evidence().values().stream().flatMap(List::stream)
                            .anyMatch(source -> name.equals(source.attachmentName()) && usable(source)))
                    .min(Comparator.comparingInt(name -> FORMATS.indexOf(format(name)))).orElse(null);
            if (preferred == null) {
                selected.addAll(names);
                continue;
            }
            String format = format(preferred);
            names.stream().filter(name -> format(name).equals(format)).forEach(selected::add);
        }
        return new ParticipationSourceSelection(Set.copyOf(selected));
    }

    boolean includes(RequirementSource source) {
        return source.attachmentName() == null || fileNames.contains(source.attachmentName());
    }

    Request outbound(ParticipationRewriteProjection.Input input) {
        return outbound(input, null);
    }

    Request outbound(ParticipationRewriteProjection.Input input, String noticeTitle) {
        var frozenIds = new HashSet<>(input.request().sources().stream().map(Source::id).toList());
        var linked = input.evidence().values().stream().flatMap(List::stream).filter(this::includes)
                .filter(source -> Objects.toString(source.sectionTitle(), "").startsWith(ParticipationReferencedSources.MARKER)).toList();
        var sources = input.availableSources().stream().filter(source ->
                input.evidence().get(source.id()).stream().anyMatch(this::includes))
                .filter(source -> !ParticipationRecruitmentScope.referenceOnly(input, List.of(source.id())))
                .filter(source -> input.evidence().get(source.id()).stream().filter(this::includes).anyMatch(original ->
                        linked.stream().noneMatch(full -> !full.equals(original)
                                && Objects.equals(full.attachmentName(), original.attachmentName())
                                && full.excerpt().contains(original.excerpt()))))
                .filter(source -> frozenIds.contains(source.id()) || input.evidence().get(source.id()).stream()
                        .filter(this::includes).anyMatch(ParticipationSourceSelection::explicit))
                .map(source -> {
                    var original = input.evidence().get(source.id()).stream().filter(this::includes).findFirst().orElseThrow();
                    String heading = withoutInferredContext(source.groupLabel());
                    String context = input.scopes() == null ? null : input.scopes().displayScope(List.of(original), original.excerpt());
                    if (context != null && !context.isBlank() && !context.equals("공통")) {
                        heading = heading == null ? "" : heading.replaceAll("(?m)^\\[상위 구역] [^\\r\\n]*(?:\\R|$)", "");
                        heading = "[상위 구역] " + context + "\n" + heading;
                    }
                    String recruitment = input.scopes() == null ? "" : input.scopes().recruitmentContext(original);
                    if (!recruitment.isBlank()) {
                        heading = Objects.toString(heading, "").replaceAll("(?m)^\\[공고 대상] [^\\r\\n]*(?:\\R|$)", "");
                        heading = "[공고 대상] " + recruitment + "\n" + heading;
                    }
                    String documentName = input.scopes() == null ? original.attachmentName() : input.scopes().documentName(original);
                    if (referenceDocument(documentName)) heading = "[참고 규정] " + documentName + "\n" + heading;
                    if (noticeTitle != null && !noticeTitle.isBlank())
                        heading = "[공고 제목] " + noticeTitle.replaceAll("\\R", " ").strip() + "\n" + heading;
                    return new Source(source.id(), original.excerpt(), heading, source.criteria(),
                            input.scopes() == null ? List.of() : input.scopes().scopeRegions(original));
                })
                .toList();
        var outlines = new LinkedHashMap<List<String>, List<String>>();
        if (input.scopes() != null) for (var source : sources) {
            var original = input.evidence().get(source.id()).stream().filter(this::includes).findFirst().orElseThrow();
            var lines = input.scopes().outline(original);
            if (!lines.isEmpty()) outlines.computeIfAbsent(lines, ignored -> new ArrayList<>()).add(source.id());
        }
        return new Request(sources, input.request().criteria(), input.request().businessTypes(),
                outlines.entrySet().stream().map(e -> new ProgramContext(e.getValue(), e.getKey())).toList());
    }

    static boolean compatibleCandidate(RequirementSource source) {
        return COMPATIBLE_SECTION.matcher(originalHeading(source)).find()
                || source.excerpt().lines().anyMatch(line -> COMPATIBLE_SECTION.matcher(line.strip()).find());
    }

    static boolean explicit(RequirementSource source) {
        // A funding/period section named "지원 조건" is not an applicant eligibility heading.
        // Mixed tables remain candidates when an actual applicant/target column is present.
        return Objects.toString(source.sectionTitle(), "").startsWith(ParticipationChecklistSources.MARKER)
                || Objects.toString(source.sectionTitle(), "").startsWith(ParticipationChecklistSources.EXCEPTION)
                || Objects.toString(source.sectionTitle(), "").startsWith(ParticipationReferencedSources.MARKER)
                || APPLICANT_SECTION.matcher(originalHeading(source)).find()
                || APPLICANT_RESTRICTION.matcher(source.excerpt()).find()
                || source.excerpt().lines().anyMatch(line -> ROLE_SECTION.matcher(line).find())
                || source.excerpt().lines().flatMap(line -> Arrays.stream(line.split("\\t")))
                        .anyMatch(cell -> APPLICANT_SECTION.matcher(cell.strip()).find());
    }

    private static String originalHeading(RequirementSource source) {
        String heading = Objects.toString(source.sectionTitle(), "");
        int original = heading.indexOf("[원문 구역] ");
        return (original >= 0 ? heading.substring(original + "[원문 구역] ".length()) : heading).strip();
    }

    private static boolean usable(RequirementSource source) {
        if (!explicit(source) || source.excerpt().getBytes(java.nio.charset.StandardCharsets.UTF_8).length > RAW_BYTE_LIMIT) return false;
        return source.excerpt().lines().map(String::strip).filter(line -> !line.isEmpty()).anyMatch(line -> {
            var heading = APPLICANT_SECTION.matcher(line);
            if (!heading.find()) return true;
            String tail = line.substring(heading.end()).replaceFirst("^[\\h:：)）]+", "");
            return !tail.isBlank() && !tail.matches("^(?:및|과|[·ㆍ]).*");
        });
    }

    private static String withoutInferredContext(String heading) {
        return heading == null ? null : heading.replaceAll("(?m)^\\[(?:적용 유형|별도 참여 역할)] [^\\r\\n]*(?:\\R|$)", "");
    }

    private static String format(String name) {
        int dot = name.lastIndexOf('.');
        return dot <= 0 ? "" : name.substring(dot + 1).toLowerCase(Locale.ROOT);
    }
}
