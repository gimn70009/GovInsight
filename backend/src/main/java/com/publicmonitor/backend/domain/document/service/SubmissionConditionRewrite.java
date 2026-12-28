package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.client.SubmissionNotesContract.ConditionRewrite;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/** Only wording changes may reach the display; IDs refer to this exact extraction request. */
final class SubmissionConditionRewrite {
    private static final Pattern ENDING = Pattern.compile("(작성|제출|발급|확인|첨부|준비|기재|날인|서명)(?:해 주세요|합니다|하세요)\\.$");
    private static final Pattern UNSAFE = Pattern.compile("[\\p{C}<>⏎]|면제|불가|불필요|제외|금지|생략|아님|예외|또는|택일|미제출|선택|불허|않|없|해당 시|경우|[다요]\\.$");

    private SubmissionConditionRewrite() {}

    static Map<SubmissionDocument, Map<String, String>> validated(
            SubmissionNotesProjection.Input input, List<ConditionRewrite> rewrites) {
        var result = new IdentityHashMap<SubmissionDocument, Map<String, String>>();
        if (rewrites == null || rewrites.size() > 24) return result;
        for (var rewrite : rewrites) {
            if (rewrite == null || rewrite.documentId() == null || rewrite.conditionIndex() < 0) continue;
            var doc = input.documents().get(rewrite.documentId());
            if (doc == null || "OPTIONAL".equals(doc.requirementLevel())) continue;
            var sent = input.request().documents().stream().filter(d -> d.id().equals(rewrite.documentId())).findFirst();
            if (sent.isEmpty() || rewrite.conditionIndex() >= sent.get().conditions().size()) continue;
            String original = sent.get().conditions().get(rewrite.conditionIndex());
            if (original.equals(doc.title()) || !equivalent(original, rewrite.text())) continue;
            result.computeIfAbsent(doc, unused -> new HashMap<>()).merge(original, rewrite.text(), (a, b) -> original);
        }
        return result;
    }

    // Compare the ordered content after removing only permitted grammatical changes.
    // Even a valid document ID cannot authorize swapping a number, target or exception.
    private static boolean equivalent(String original, String text) {
        if (text == null || text.length() > 300 || UNSAFE.matcher(original).find()) return false;
        var ending = ENDING.matcher(text);
        if (!ending.find()) return false;
        String source = original.strip().replaceFirst("^[-•]\\h+", "").replaceFirst("[.。]$", "");
        String stem = text.substring(0, ending.start()).strip();
        String verb = ending.group(1);
        if (source.startsWith("제출 대상:"))
            return verb.equals("제출") && source.substring("제출 대상:".length()).strip().equals(stem.replaceFirst("[이가]$", ""));
        if (source.endsWith("(자유양식)"))
            return verb.equals("작성") && stem.endsWith(" 자유양식으로")
                    && source.replaceFirst("\\(자유양식\\)$", "").strip().equals(stem.replaceFirst("[은는] 자유양식으로$", ""));
        if (source.endsWith(verb)) source = source.substring(0, source.length() - verb.length()).strip();
        else if (!verb.equals("준비")) return false;
        return !source.isBlank() && compact(source).equals(compact(stem.replaceFirst("[을를]$", "")));
    }

    private static String compact(String value) {
        return value.replace("확인한 후", "확인 후").replaceAll("\\h+", "");
    }

    static SubmissionDocument apply(SubmissionDocument doc, Map<String, String> rewrites) {
        if (rewrites == null) return doc;
        var conditions = doc.conditions().stream().map(c -> rewrites.getOrDefault(c, c)).toList();
        return new SubmissionDocument(doc.title(), doc.detail(), doc.requirementLevel(), doc.stage(), doc.appliesTo(),
                doc.source(), doc.documentNames(), conditions, doc.formats());
    }
}
