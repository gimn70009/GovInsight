package com.publicmonitor.backend.domain.report;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;

/** Lossless plain-text delivery of the same content used by email. */
public final class ReportTelegramTemplate {
    private static final int LIMIT = 4096;
    private static final Pattern NOTICE = Pattern.compile("(?m)^공고 \\d+ · 기회점수 (?:\\d+점|미산정) · [^\\r\\n]+$");

    private ReportTelegramTemplate() {}

    public static List<String> render(String text, int formatVersion) {
        if (formatVersion == 0) return split(text);
        if (formatVersion != 1) throw new IllegalArgumentException("지원하지 않는 텔레그램 표시 버전입니다.");
        if (text == null || text.isBlank()) throw new IllegalArgumentException("발송 내용이 비어 있습니다.");
        String formatted = NOTICE.matcher(text).replaceAll("━━━━━━━━━━━━━━\n📌 $0");
        formatted = formatted.replaceAll("(?m)^제출기한:", "📅 제출기한:")
                .replaceAll("(?m)^종합 검토:", "🔎 종합 검토:")
                .replaceAll("(?m)^우선 확인사항:", "✅ 우선 확인사항:")
                .replaceAll("(?m)^준비 일정:", "🗓️ 준비 일정:")
                .replaceAll("(?m)^공고 원문:", "🔗 공고 원문:");
        return split(formatted);
    }

    public static List<String> split(String text) {
        if (text == null || text.isBlank()) throw new IllegalArgumentException("발송 내용이 비어 있습니다.");
        var messages = new ArrayList<String>();
        int start = 0;
        while (start < text.length()) {
            int end = Math.min(start + LIMIT, text.length());
            if (end < text.length()) {
                // Prefer a paragraph/line boundary; never split a UTF-16 surrogate pair.
                int newline = text.lastIndexOf('\n', end - 1);
                if (newline > start && !text.substring(start, newline + 1).isBlank()) end = newline + 1;
                if (Character.isHighSurrogate(text.charAt(end - 1)) && Character.isLowSurrogate(text.charAt(end))) end--;
            }
            messages.add(text.substring(start, end));
            start = end;
        }
        return List.copyOf(messages);
    }
}
