package com.publicmonitor.backend.domain.report;

import static org.assertj.core.api.Assertions.*;
import org.junit.jupiter.api.Test;

class ReportTelegramTemplateTest {
    @Test void decoratesNoticeBoundariesAndKeySectionsWithoutChangingEmailContent() {
        String email = "보고서\n신규 2건\n\n공고 01 · 기회점수 80점 · 신규\n공공기관: 기관\n"
                + "사업 유형: 기술개발\n사업 담당기관: 주관 · 기관\n사업명: 공고 A\n지원규모: 5억 원\n사업 설명: 설명 & <태그>\n"
                + "제출기한: 2026년 12월 31일\n\n종합 검토: 검토 의견\n우선 확인사항:\n1. 요건 확인\n2. 서류 준비\n"
                + "준비 일정: 7일\n공고 원문: https://example.org/?a=1&b=2\n"
                + "\n공고 02 · 기회점수 미산정 · 변경\n사업명: 공고 B\n";
        String telegram = String.join("", ReportTelegramTemplate.render(email, 1));
        assertThat(telegram).contains("━━━━━━━━━━━━━━\n📌 공고 01", "━━━━━━━━━━━━━━\n📌 공고 02",
                "📅 제출기한:", "🔎 종합 검토:", "✅ 우선 확인사항:", "🗓️ 준비 일정:", "🔗 공고 원문:");
        String undecorated = telegram.replace("━━━━━━━━━━━━━━\n📌 ", "")
                .replace("📅 제출기한:", "제출기한:").replace("🔎 종합 검토:", "종합 검토:")
                .replace("✅ 우선 확인사항:", "우선 확인사항:").replace("🗓️ 준비 일정:", "준비 일정:")
                .replace("🔗 공고 원문:", "공고 원문:");
        assertThat(undecorated).isEqualTo(email);
        assertThat(email).doesNotContain("📌", "━━━━━━━━━━━━━━");
        assertThat(ReportTelegramTemplate.render(email, 0)).isEqualTo(ReportTelegramTemplate.split(email));
    }

    @Test void decorationCountsTowardMessageLimitAndDoesNotRemoveAnyNotice() {
        String email = ("공고 01 · 기회점수 80점 · 신규\n사업 설명: " + "설명😀".repeat(500)
                + "\n제출기한: 미정\n종합 검토: 검토\n우선 확인사항:\n1. 확인\n준비 일정: 7일\n공고 원문: https://example.org\n\n").repeat(8);
        var messages = ReportTelegramTemplate.render(email, 1);
        assertThat(messages).hasSizeGreaterThan(1);
        assertThat(messages).allSatisfy(part -> {
            assertThat(part.length()).isLessThanOrEqualTo(4096);
            assertThat(Character.isLowSurrogate(part.charAt(0))).isFalse();
            assertThat(Character.isHighSurrogate(part.charAt(part.length() - 1))).isFalse();
        });
        assertThat(String.join("", messages).split("📌 공고", -1)).hasSize(9);
    }

    @Test void shortTextIsSentUnchanged() {
        String body = "사업명: 공고\n지원규모: 5억 원\n종합 검토: 내용 & <태그> [원문](https://example.org)";
        assertThat(ReportTelegramTemplate.split(body)).containsExactly(body);
    }

    @Test void longTextRetainsAllNoticesFieldsLinksAndWhitespace() {
        String body = "보고서\n" + ("공고 · 기회점수 80점\n사업 설명: " + "설명".repeat(600)
                + "\n종합 검토: 참여 가능\n우선 확인사항: 인증 필요\n준비 일정: 7일\n공고 원문: https://example.org/?a=1&b=2\n\n").repeat(20);
        var parts = ReportTelegramTemplate.split(body);
        assertThat(parts).hasSizeGreaterThan(1);
        assertThat(String.join("", parts)).isEqualTo(body);
        assertThat(parts).allSatisfy(part -> assertThat(part.length()).isBetween(1, 4096));
    }

    @Test void boundaryAndSurrogatePairsRemainIntact() {
        for (String body : java.util.List.of("가".repeat(4096), "가".repeat(4097), "가".repeat(4095) + "😀끝", "😀".repeat(5000))) {
            var parts = ReportTelegramTemplate.split(body);
            assertThat(String.join("", parts)).isEqualTo(body);
            assertThat(parts).allSatisfy(part -> {
                assertThat(part.length()).isLessThanOrEqualTo(4096);
                assertThat(Character.isLowSurrogate(part.charAt(0))).isFalse();
                assertThat(Character.isHighSurrogate(part.charAt(part.length() - 1))).isFalse();
            });
        }
    }

    @Test void linkLinesThatFitOneMessageAreNotCutInTheMiddle() {
        String url = "공고 원문: https://example.org/?key=" + "a".repeat(3000);
        String body = "사업 설명: " + "나".repeat(1500) + "\n" + url + "\n";
        var parts = ReportTelegramTemplate.split(body);
        assertThat(String.join("", parts)).isEqualTo(body);
        assertThat(parts).anySatisfy(part -> assertThat(part).contains(url));
    }

    @Test void emptyContentIsNotSent() {
        assertThatIllegalArgumentException().isThrownBy(() -> ReportTelegramTemplate.split("  "));
        assertThatIllegalArgumentException().isThrownBy(() -> ReportTelegramTemplate.split(null));
    }
}
