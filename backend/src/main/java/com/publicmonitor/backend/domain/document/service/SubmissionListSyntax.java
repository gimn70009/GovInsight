package com.publicmonitor.backend.domain.document.service;

import java.util.regex.Pattern;

/** Syntax shared by explicit submission lists; broader noun labels stay inside that context. */
final class SubmissionListSyntax {
    static final String BULLET = "[○◦●ㅇ•·ㆍ‧▪▫‣∙–-]";
    private static final String NUMBER = "(?:[①-⑳]|[0-9]+[.)]|[가-하][.)]|[（(][0-9]+[)）])";
    private static final Pattern MARKER = Pattern.compile("^(?:(?:[□■*]|" + BULLET + "|" + NUMBER + ")\\h*)+");
    private static final Pattern NUMBERED = Pattern.compile("^(?:" + BULLET + "\\h*)?" + NUMBER);
    private static final Pattern POINT = Pattern.compile("^" + BULLET + "(?=\\h*\\S)");
    private static final Pattern INDEX = Pattern.compile("[0-9]+|[①-⑳가-하]");
    private static final Pattern ANNOTATION = Pattern.compile("\\h+[*※]\\h*");
    private static final Pattern NOMINAL = Pattern.compile("^.{0,150}?(?:정관|규약|약정|협약|명부|목록|현황|내역|증명서류|증명자료"
            + "|허가증|검토표|점검표|인감계|(?:계획서|보고서)\\h*제본(?:\\h*\\d+\\h*부)?|(?:증명서|증빙자료|증빙서류)\\h*일체|소개서|협약서|실적|이력|포트폴리오|사진|영상|도면|원본|사양서|내역서|인증서|추천장|위임장|증빙|실적자료)"
            + "(?:\\h*등)?(?:\\h*[（(][^\\n]{0,100}[)）])?(?:\\h*(?:각\\h*)?\\d+\\h*(?:부|매))?$");
    private static final Pattern REFERENCE = Pattern.compile("^[（(\\[].{0,80}(?:참조|참고|별첨|별지|붙임|서식|양식).{0,20}[)）\\]]$");

    private SubmissionListSyntax() {}
    static String unmarked(String line) { return MARKER.matcher(line.strip()).replaceFirst("").strip(); }
    static String title(String line) {
        String value = unmarked(line);
        var note = ANNOTATION.matcher(value);
        if (note.find()) value = value.substring(0, note.start());
        return SubmissionDocumentResolver.cleanTitle(value);
    }
    static String annotation(String line) {
        var note = ANNOTATION.matcher(line);
        return note.find() ? line.substring(note.end()).strip() : "";
    }
    static boolean reference(String text) {
        return REFERENCE.matcher(text.strip()).matches()
                && !text.matches(".*(?:해당|경우|한함|한하여|한해|제외|면제|선택|불필요|만[)）]).*");
    }
    static boolean group(String text) { return unmarked(text).matches("(?:첨부|추가|구비|제출)\\h*(?:서류|자료)(?:\\h*[（(][^\\n]{1,100}[)）])?\\h*[:：]?"); }
    static String marker(String line) {
        var marker = NUMBERED.matcher(line.strip());
        if (!marker.find()) {
            var point = POINT.matcher(line.strip());
            return point.find() ? point.group() : "";
        }
        String value = marker.group().replaceFirst("^" + BULLET + "\\h*", "");
        return value.replaceAll("[0-9]+", "0").replaceAll("[①-⑳]", "①").replaceAll("[가-하]", "가");
    }
    static boolean follows(String previous, String next) {
        String style = marker(previous);
        if (style.isEmpty() || !style.equals(marker(next))) return false;
        if (POINT.matcher(previous).find() && !NUMBERED.matcher(previous).find()) return true;
        return index(next) == index(previous) + 1;
    }

    static boolean firstNumber(String line) {
        return NUMBERED.matcher(line).find() && index(line) == 1;
    }

    private static int index(String line) {
        var index = INDEX.matcher(line);
        if (!index.find() || index.group().length() > 4) return -1;
        String value = index.group();
        if (Character.isDigit(value.charAt(0))) return Integer.parseInt(value);
        return value.charAt(0) >= '가' ? "가나다라마바사아자차카타파하".indexOf(value) : value.charAt(0);
    }
    static boolean document(String line) {
        if (line.strip().matches("^[*※].*") || group(line)) return false;
        String title = title(line);
        return SubmissionDocumentResolver.isDocument(title)
                || (!marker(line).isEmpty() && (NOMINAL.matcher(title).matches()
                    || title.matches("(?i)제출\\h*서류\\h*USB\\h*\\d+\\h*개")));
    }
}
