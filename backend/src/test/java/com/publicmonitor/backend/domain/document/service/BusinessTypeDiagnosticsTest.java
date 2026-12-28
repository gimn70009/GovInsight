package com.publicmonitor.backend.domain.document.service;

import static org.assertj.core.api.Assertions.assertThat;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import tools.jackson.databind.json.JsonMapper;

class BusinessTypeDiagnosticsTest {
    private final JsonMapper mapper = JsonMapper.builder().build();
    private static final String QUOTE = "기업의 생산 시스템 구축을 지원합니다.";

    @ParameterizedTest
    @ValueSource(strings = {"붙임 1 공고문", "[붙임 2] 참여기업 모집공고", "별첨 제3호 사업 안내문"})
    void 번호가_붙은_실제_공고를_보존하고_뒤의_서식은_제외한다(String heading) {
        String body = heading + "\n□ 지원내용: " + QUOTE + "\n별첨 2 신청서\n□ 지원내용: 연구개발 지원";
        var result = diagnose(body, List.of(), saved("NOTICE_BODY", null, QUOTE));
        assertThat(result.summary().code()).isEqualTo("ADOPTION");
        assertThat(result.decisionReason()).isEqualTo("SAVED_CLASSIFICATION");
        assertThat(result.storedReason()).isEqualTo("VALIDATED");
        assertThat(result.summary().sources().getFirst().excerpt()).isEqualTo(QUOTE);
        var fallback = diagnose(body, List.of(), null);
        assertThat(fallback.summary().code()).isEqualTo("ADOPTION");
        assertThat(fallback.summary().details()).isEmpty();
        var rejected = diagnose(body, List.of(), saved("NOTICE_BODY", null, "연구개발 지원"));
        assertThat(rejected.storedReason()).isEqualTo("EXCLUDED_SOURCE_SECTION");
        assertThat(rejected.decisionReason()).isEqualTo("RULE_CLASSIFICATION");
    }

    @ParameterizedTest
    @ValueSource(strings = {"붙임 1 공고문 작성 예시", "서식 1 공고문", "별첨 1 신청서 (모집공고 참고)",
            "붙임 1", "별지 2 사업계획서", "작성 예시 모집공고"})
    void 공고라는_단어가_있어도_작성_서식은_지원_근거가_아니다(String heading) {
        var result = diagnose(heading + "\n□ 지원내용: " + QUOTE, List.of(), saved("NOTICE_BODY", null, QUOTE));
        assertThat(result.summary().status()).isEqualTo("REVIEW_REQUIRED");
        assertThat(result.storedReason()).isEqualTo("EXCLUDED_SOURCE_SECTION");
        assertThat(result.decisionReason()).isEqualTo("NO_USABLE_SOURCE");
    }

    @Test
    void 첨부_파싱_실패와_정상_파싱된_빈_텍스트를_구분한다() {
        var failed = diagnose(null, List.of(file("공고.pdf", null, AttachmentParseStatus.FAILED)), saved("ATTACHMENT", "공고.pdf", QUOTE));
        assertThat(failed.storedReason()).isEqualTo("SOURCE_NOT_READY");
        assertThat(failed.failedAttachmentCount()).isEqualTo(1);
        assertThat(failed.emptyAttachmentCount()).isEqualTo(1);
        assertThat(failed.decisionReason()).isEqualTo("NO_USABLE_SOURCE");
        var empty = diagnose(null, List.of(file("공고.pdf", "", AttachmentParseStatus.COMPLETED)), saved("ATTACHMENT", "공고.pdf", QUOTE));
        assertThat(empty.storedReason()).isEqualTo("SOURCE_TEXT_UNAVAILABLE");
        assertThat(empty.failedAttachmentCount()).isZero();
    }

    @Test
    void 출처_누락_중복_제외와_인용_불일치를_구분한다() {
        var good = file("공고.pdf", QUOTE, AttachmentParseStatus.COMPLETED);
        assertThat(diagnose(null, List.of(good), saved("ATTACHMENT", "다른공고.pdf", QUOTE)).storedReason()).isEqualTo("SOURCE_NOT_FOUND");
        assertThat(diagnose(null, List.of(good, good), saved("ATTACHMENT", "공고.pdf", QUOTE)).storedReason()).isEqualTo("AMBIGUOUS_SOURCE");
        var form = file("신청서.pdf", QUOTE, AttachmentParseStatus.COMPLETED);
        assertThat(diagnose(null, List.of(form), saved("ATTACHMENT", "신청서.pdf", QUOTE)).storedReason()).isEqualTo("EXCLUDED_SOURCE");
        var mismatch = diagnose("다른 안내 내용입니다.", List.of(), saved("NOTICE_BODY", null, QUOTE));
        assertThat(mismatch.storedReason()).isEqualTo("QUOTE_MISMATCH");
        assertThat(mismatch.rejectedSourceIndex()).isZero();
        assertThat(mismatch.summary().status()).isEqualTo("REVIEW_REQUIRED");
    }

    @ParameterizedTest
    @ValueSource(strings = {"향후 설비 도입으로 연계 가능합니다.", "연구개발 지원 불가 안내입니다."})
    void 미래_연계와_지원불가_문장은_여전히_제외한다(String quote) {
        assertThat(diagnose(quote, List.of(), saved("NOTICE_BODY", null, quote)).storedReason()).isEqualTo("UNSUPPORTED_EVIDENCE");
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
            "{}|NO_SAVED_CLASSIFICATION", "{\"businessType\":null}|NO_SAVED_CLASSIFICATION",
            "{broken|INVALID_SAVED_PAYLOAD", "null|INVALID_SAVED_PAYLOAD",
            "{\"businessType\":42}|INVALID_SAVED_PAYLOAD"
    })
    void 저장값의_부재와_손상을_구분한다(String saved, String reason) {
        assertThat(diagnose("원문 안내입니다.", List.of(), saved).storedReason()).isEqualTo(reason);
        assertThat(diagnose("원문 안내입니다.", List.of(), null).storedReason()).isEqualTo("NO_SAVED_ANALYSIS");
    }

    private static final String OUTLINE = "< 목 차 >\n1. 사업개요\n1-1. 사업목적\n2. 추진체계\n[별첨1] 작성 예시\n";
    private static final String TABLE = "1-3. 사업비 지원 규모 및 기간\n[표]\n구분\tR&D\n지원규모\t총 10억원 내외";

    @Test
    void 목차의_별첨과_실제_별첨_사이에서_공고_지원규모를_확인한다() {
        var body = OUTLINE + "1\n사업 개요\n" + TABLE + "\n[별첨1] 신청서\n□ 지원내용: " + QUOTE;
        var result = diagnose(null, List.of(file("공고.hwpx", body, AttachmentParseStatus.COMPLETED)), null);
        assertThat(result.summary().code()).isEqualTo("RND");
        assertThat(result.summary().sources()).singleElement().satisfies(source -> {
            assertThat(source.excerpt()).isEqualTo(TABLE);
            assertThat(source.attachmentName()).isEqualTo("공고.hwpx");
        });
    }

    @Test
    void 한줄_본문도_공백을_바꾸지_않고_표의_활동과_금액을_함께_확인한다() {
        String table = "1-3. 사업비 지원 규모 및 기간 * 금액은 변경 가능 구분 R&D 지원규모 총 10억원 내외";
        String body = OUTLINE.replace('\n', ' ') + "1 사업 개요 " + "일반 안내 ".repeat(300) + table;
        var result = diagnose(body, List.of(), null);
        assertThat(result.summary().code()).isEqualTo("RND");
        assertThat(result.summary().sources().getFirst().excerpt()).isEqualTo(table);
    }

    @ParameterizedTest
    @ValueSource(strings = {"[별첨1] 신청서\n", "다른 사업 ", "작성 예시\n"})
    void 참고자료의_지원규모는_제외한다(String prefix) {
        assertThat(diagnose(prefix + TABLE, List.of(), null).summary().code()).isNull();
    }

    @Test
    void 검증된_대표_활동은_유지하고_불일치한_부가_인용과_설명은_제거한다() {
        String saved = mapper.writeValueAsString(Map.of("businessType", Map.of("primaryType", "ADOPTION",
                "explanation", "교육도 지원합니다.", "details", List.of("추가 교육"), "sources", List.of(
                Map.of("origin", "NOTICE_BODY", "excerpt", QUOTE),
                Map.of("origin", "NOTICE_BODY", "excerpt", "원문에 없는 추가 교육입니다.")))));
        var result = diagnose(QUOTE, List.of(), saved);
        assertThat(result.storedReason()).isEqualTo("VALIDATED_PRIMARY");
        assertThat(result.rejectedSourceIndex()).isEqualTo(1);
        assertThat(result.summary().sources()).hasSize(1);
        assertThat(result.summary().explanation()).isEqualTo(QUOTE);
        assertThat(result.summary().details()).isEmpty();
        assertThat(diagnose("원문에 없는 추가 교육입니다.", List.of(), saved).summary().code()).isNull();
    }

    private BusinessTypeResolver.Resolution diagnose(String body, List<DocumentAttachment> files, String saved) {
        return BusinessTypeResolver.diagnose("사업 안내", body, files, saved, null, mapper);
    }

    private String saved(String origin, String name, String quote) {
        var source = new LinkedHashMap<String, Object>();
        source.put("origin", origin);
        source.put("attachmentName", name);
        source.put("excerpt", quote);
        return mapper.writeValueAsString(Map.of("businessType", Map.of("primaryType", "ADOPTION",
                "explanation", "생산 시스템 도입을 지원합니다.", "details", List.of(), "sources", List.of(source))));
    }

    private DocumentAttachment file(String name, String text, AttachmentParseStatus status) {
        return DocumentAttachment.create(null, name, "https://example.com/file", "pdf", "application/pdf",
                100L, "a".repeat(64), text, status, null);
    }
}
