package com.publicmonitor.backend.domain.analysis.service;
import com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsData.Preset;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import java.util.regex.Pattern;
public final class OpportunitySettingsMetadata {
    public static final int CURRENT_SCORING_POLICY_VERSION = 19;

    public static JsonNode matchingEvidence(String assessment, long revision, ObjectMapper mapper) {
        if (assessment == null || assessment.isBlank()) return null;
        try {
            var saved = mapper.readTree(assessment);
            if (saved.path("settingsRevision").asLong(-1) != revision
                    || saved.path("scoringPolicyVersion").asInt(0) != CURRENT_SCORING_POLICY_VERSION) return null;
            var evidence = saved.path("scoringEvidence");
            return evidence.isObject() ? evidence : null;
        } catch (RuntimeException ignored) {
            return null;
        }
    }
    private static final Pattern STATUS_CLAIM = Pattern.compile(
            "현재(?:신규)?(?:신청|접수)(?:이|은|가|는|을)?(?:가능|불가|받고|기간중|중)"
            + "|(?:신청|접수)(?:도|는|가)?(?:이미)?(?:종료되었|종료됐|마감되었|마감됐)"
            + "|현재(?:신규)?신청할수(?:있|없)|까지였습니다|아직종료되지않");
    private static final Pattern DATE = Pattern.compile(
            "(?<!\\d)20\\d{2}\\s*[-./년]\\s*\\d{1,2}\\s*[-./월]\\s*\\d{1,2}(?!\\d)");
    private static final Pattern WORD_DASH = Pattern.compile("\\p{L}[-–—]\\p{L}");
    private static final Pattern UNCERTAIN = Pattern.compile("미정|상시|소진|변경|취소|또는|별도\\s*공지");
    private static final Pattern EARLY_CLOSURE = Pattern.compile("예산\\s*소진\\s*(?:시|될\\s*경우|하면)");
    private static final Pattern SUPPORT = Pattern.compile(
            "수출바우처|수출지원|판로개척|바이어매칭|설비고도화|공정자동화|데이터수집장치|사업화프로그램");
    private OpportunitySettingsMetadata() {}
    public static long revision(String assessment, ObjectMapper mapper) {
        if (assessment == null || assessment.isBlank()) return 0;
        try { return mapper.readTree(assessment).path("settingsRevision").asLong(0); }
        catch (RuntimeException e) { return 0; }
    }
    public static Preset preset(JsonNode node) {
        try { return Preset.valueOf(node.path("preset").asString("FIT")); }
        catch (IllegalArgumentException e) { return Preset.FIT; }
    }
    public static int scoringPolicyVersion(String assessment, ObjectMapper mapper) {
        if (assessment == null || assessment.isBlank()) return 0;
        try { return mapper.readTree(assessment).path("scoringPolicyVersion").asInt(0); }
        catch (RuntimeException e) { return 0; }
    }
    // Versions through 5 could mistake a hyphen in a portal name following a date for a range.
    public static String missedDeadline(String assessment, String summary, ObjectMapper mapper) {
        if (summary == null || assessment == null || !assessment.contains("기한 미확인")
                && !assessment.contains("남은 기간을 계산할 수 없습니다")) return null;
        try {
            var stored = mapper.readTree(assessment);
            int version = stored.path("scoringPolicyVersion").asInt(0);
            if (version >= 8) return null;
            String field = mapper.readTree(summary).path("applicationDeadline").asString("").strip();
            var dates = DATE.matcher(field);
            if (!dates.find()) return null;
            String tail = field.substring(dates.end());
            boolean early = EARLY_CLOSURE.matcher(tail).find() && tail.contains("까지")
                    && !UNCERTAIN.matcher(EARLY_CLOSURE.matcher(field).replaceAll("")).find();
            boolean portal = version < 6 && WORD_DASH.matcher(tail).find() && !UNCERTAIN.matcher(field).find();
            if (dates.find() || !(early || portal)
                    || !(tail.contains("까지") || field.contains("마감") || field.contains("기한"))) return null;
            for (var dimension : stored.path("dimensions")) {
                if (!"URGENCY".equals(dimension.path("type").asString(""))) continue;
                String reason = dimension.path("reason").asString("");
                if (dimension.path("score").asInt(-1) == 10
                        && (reason.contains("기한 미확인") || reason.contains("남은 기간을 계산할 수 없습니다"))) {
                    return field;
                }
            }
        } catch (RuntimeException ignored) {
            // A malformed legacy summary is not evidence of a missed date.
        }
        return null;
    }

    // Limit paid refreshes to stored decisions affected by the old single-match policy.
    private static boolean needsPreferenceReview(String assessment, ObjectMapper mapper) {
        for (var dimension : mapper.readTree(assessment).path("dimensions")) {
            if (!"COMPANY_FIT".equals(dimension.path("type").asString(""))) continue;
            boolean missedIndustry = false;
            boolean partialTask = false;
            for (var item : dimension.path("breakdown")) {
                String label = item.path("label").asString("");
                int points = item.path("score").asInt(-1);
                if ("관심 산업".equals(label) && points == 0) missedIndustry = true;
                if ("기술·과업".equals(label) && points == 20) partialTask = true;
                if ("참여 역할".equals(label) && points == 20) {
                    String quote = item.path("quote").asString("").replaceAll("\\s+", "");
                    if (quote.contains("참여기업") && !quote.contains("공급")
                            && item.path("description").asString("").contains("공급기업")) return true;
                }
            }
            return missedIndustry && partialTask;
        }
        return false;
    }

    private static boolean needsContextReview(String assessment, ObjectMapper mapper,
                                              String proposal, String summary) {
        String text = ((proposal == null ? "" : proposal) + " " + (summary == null ? "" : summary))
                .replaceAll("\\s+", "");
        if (text.contains("불가능한상태는아닙니다") || text.contains("불가능한것은아닙니다")
                || text.contains("등록유형만으로") && text.contains("법」제")) return true;
        boolean supported = SUPPORT.matcher(text).find();
        for (var dimension : mapper.readTree(assessment).path("dimensions")) {
            for (var item : dimension.path("breakdown")) {
                int points = item.path("score").asInt(-1);
                String quote = item.path("quote").asString("").replaceAll("\\s+", "");
                String label = item.path("label").asString("");
                if ("사업 유형".equals(label) && (points == 0 || points == 15)
                        && (supported || SUPPORT.matcher(quote).find())) return true;
                if ("기술·과업".equals(label) && points == 40
                        && (text.contains("예시") || quote.contains("예시")
                        || item.path("description").asString("").contains("기업을 모집하는 기술 분야")
                        && !quote.contains("모집") && !quote.contains("지원"))) return true;
            }
        }
        return false;
    }

    // Revisit only results with evidence of a lost industry, role or partial capability.
    private static boolean needsScopeReview(String assessment, ObjectMapper mapper) {
        boolean missingIndustry = false;
        boolean matchedTask = false;
        boolean matchedRole = false;
        boolean unknownTechnology = false;
        boolean hasExperience = false;
        for (var dimension : mapper.readTree(assessment).path("dimensions")) {
            for (var item : dimension.path("breakdown")) {
                int points = item.path("score").asInt(-1);
                switch (item.path("label").asString("")) {
                    case "관심 산업" -> missingIndustry = points == 0 || points == 15;
                    case "기술·과업" -> matchedTask = points > 0;
                    case "참여 역할" -> matchedRole = points == 20;
                    case "기술 대응" -> unknownTechnology = points == 0;
                    case "완료 실적" -> hasExperience = points > 0;
                    case "사업 유형" -> {
                        if (points > 0 && item.path("description").asString("").contains("시설·입주")
                                && item.path("quote").asString("").contains("설비")) return true;
                    }
                    default -> { }
                }
            }
        }
        return matchedTask && (missingIndustry && matchedRole || unknownTechnology && hasExperience);
    }

    public static boolean requiresScoringUpgrade(String assessment, ObjectMapper mapper,
                                                 boolean reviewSavedProfile, String proposal, String summary) {
        return requiresScoringUpgrade(assessment, mapper, reviewSavedProfile, proposal, summary, null);
    }

    public static boolean requiresScoringUpgrade(String assessment, ObjectMapper mapper,
                                                 boolean reviewSavedProfile, String proposal, String summary,
                                                 String narrative) {
        int version = scoringPolicyVersion(assessment, mapper);
        if (version == 0) return true;
        if (version >= CURRENT_SCORING_POLICY_VERSION) return false;
        if (missedDeadline(assessment, summary, mapper) != null) return true;
        if (version >= 4 && version < 7 && needsPreferenceReview(assessment, mapper)) return true;
        if (version >= 4 && version < 8 && needsContextReview(assessment, mapper, proposal, summary)) return true;
        if (version == 8 && needsScopeReview(assessment, mapper)) return true;
        if (version == 9 && needsScheduleReview(proposal, summary, mapper)) return true;
        if (version == 10 && needsIntakeReview(assessment, summary, narrative, mapper)) return true;
        if (!reviewSavedProfile || version >= 5) return false;
        if (version == 1) return true;
        // Do not replay paid analyses of general announcements and selection results.
        if (proposal == null || proposal.isBlank()) return false;
        try {
            String type = mapper.readTree(proposal).path("documentType").asString("");
            return "PROPOSAL_REQUEST".equals(type) || "BUSINESS_NOTICE".equals(type);
        } catch (RuntimeException ignored) {
            return false;
        }
    }

    private static boolean needsIntakeReview(String assessment, String summary, String narrative, ObjectMapper mapper) {
        if (summary == null) return false;
        try {
            String field = mapper.readTree(summary).path("applicationDeadline").asString("");
            var date = DATE.matcher(field);
            if (!date.find()) return false;
            // A distant deadline can legitimately score 10. Check the explanation too.
            if (field.contains("수정") || field.contains("저장")) {
                for (var dimension : mapper.readTree(assessment).path("dimensions")) {
                    if (!"URGENCY".equals(dimension.path("type").asString(""))) continue;
                    String reason = dimension.path("reason").asString("");
                    if (reason.contains("남은 기간을 계산할 수 없습니다") || reason.contains("기한 미확인")) {
                        return true;
                    }
                }
            }
            if (narrative == null || !EARLY_CLOSURE.matcher(field).find()) return false;
            String day = date.group().replaceAll("\\s+", "");
            String text = narrative.replaceAll("\\s+", "");
            return text.indexOf(day) != text.lastIndexOf(day);
        } catch (RuntimeException ignored) {
            return false;
        }
    }

    private static boolean needsScheduleReview(String proposal, String summary, ObjectMapper mapper) {
        if (summary == null) return false;
        try {
            String field = mapper.readTree(summary).path("applicationDeadline").asString("");
            if (!DATE.matcher(field).find()) return false;
            String text = (field + (proposal == null ? "" : proposal)).replaceAll("\\s+", "");
            return STATUS_CLAIM.matcher(text).find() || field.replaceAll("\\s+", "").contains("수정제출");
        } catch (RuntimeException ignored) {
            return false;
        }
    }
}
