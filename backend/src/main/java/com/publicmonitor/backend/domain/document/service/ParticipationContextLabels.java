package com.publicmonitor.backend.domain.document.service;

import java.util.Arrays;
import java.util.Set;
import java.util.regex.Pattern;

/** Label validation never changes a condition, its evidence or the saved model response. */
final class ParticipationContextLabels {
    private ParticipationContextLabels() {}

    static boolean typeHeading(String compact) {
        return compact.matches("(?:지원|모집|공모)?(?:세부|내역)?(?:사업|과제)?(?:지원)?(?:유형|구분|종류|분류)(?:별안내|안내)?");
    }

    static boolean description(String value) {
        return value.replaceAll("\\s+", "").matches(
                ".*(?:하여|하며|하도록|하는경우|에따라|중선택|중택|할수있|합니다|됩니다|해야함).*");
    }

    static boolean programRole(String value) {
        return value.strip().matches(".+(?:구성한|구성된|보유한|소재한|영위하는|충족하는|해당하는)"
                + ".{0,30}(?:기업|기관|단체|협의체|컨소시엄)")
                || value.strip().matches("(?:협의체|컨소시엄|기업|기관|공모대상과제|모집대상|신청주체)"
                + "|(?:(?:총괄|공동|주관|연계|참여|수행|운영|신청|도입|공급)\\s*)+"
                + "(?:기업|기관|지역|연구개발기관|연구자|연구원|책임자)");
    }

    static boolean structural(String value) {
        String label = value.replaceAll("\\s+", "").replaceFirst(
                "^(?:\\(?(?:[0-9]+(?:-[0-9]+)*|[가-힣]|[IVXⅠ-Ⅻ]+)[.)]|[①-⑳])", "");
        if (label.matches(".+(?:모집(?:공고|안내)?|선정공고|신청안내)")) return true;
        String[] parts = label.split("[-–—>›/:：·ㆍ|]+", -1);
        return Arrays.stream(parts).allMatch(part -> part.matches(
                "(?:사업|과제)?(?:개요|목적|내용|수행내용)|지원분야|수행내용"
                + "|(?:신청|지원|참여)?(?:자격|요건|대상)|지원내용|제출서류|신청서류"
                + "|신청방법|접수방법|평가방법|평가기준|선정기준|평가|유의사항"
                + "|(?:신청)?자격(?:적정성)?확인서|신청서|신청서식|서식|작성예시"));
    }

    static String audience(String value, String evidence) {
        if (value == null || value.isBlank() || structural(value)) return null;
        String label = value.strip();
        String cited = evidence.replaceAll("\\s+", "");
        if (supported(label, cited)) return label;
        var gloss = Pattern.compile("([^()（）]+)[(（]([^()（）]+)[)）]").matcher(label);
        if (gloss.matches()) {
            String core = gloss.group(1).strip();
            if (supported(core, cited)) return core;
            if (Set.of("신청자", "신청기관", "신청기업").contains(core)
                    && supported(gloss.group(2), cited)) return gloss.group(2).strip();
        }
        String applicant = label.replaceFirst("\\s+신청자$", "");
        return !applicant.equals(label) && supported(applicant, cited) ? applicant : null;
    }

    private static boolean supported(String label, String cited) {
        var words = Arrays.stream(label.split("[\\s·ㆍ‧,/()（）]+"))
                .filter(word -> !word.isBlank() && !Set.of("및", "또는", "와", "과", "등").contains(word)).toList();
        return !words.isEmpty() && words.stream().allMatch(cited::contains);
    }
}
