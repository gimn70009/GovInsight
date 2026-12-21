package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.*;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;
import static org.assertj.core.api.Assertions.assertThat;
import static com.publicmonitor.backend.domain.document.client.ParticipationRewriteContract.*;

class ParticipationEvidenceQualityTest {
    @Test void sharedEvidenceCases() throws Exception {
        var cases = JsonMapper.builder().build().readTree(Files.readString(Path.of("../test-fixtures/participation-evidence-cases.json")));
        for (var c : cases) assertThat(ParticipationEvidenceQuality.rejection(c.path("text").asString(),
                c.path("quote").asString(), c.path("kind").asString(), c.path("heading").asString(),
                c.path("detail").asBoolean())).as(c.path("name").asString()).isEqualTo(c.path("reason").asString(null));
    }

    @Test void removesUnconfirmedRulesFromStoredDisplayWithoutDroppingOtherConditions() {
        var applicant = savedEntry("신청 자격의 구체적인 요건을 확인할 수 없습니다.", "4-1. 신청자격");
        var sector = savedEntry("지원 대상 분야의 구체적인 범위를 확인할 수 없습니다.", "1-2. 지원대상분야");
        var valid = savedEntry("중소기업만 신청할 수 있습니다.", "신청 대상은 중소기업");
        for (boolean mixed : List.of(false, true)) {
            var rows = List.of(
                    new ParticipationCriterionRow("BUSINESS_FORM", "신청 주체", "STATED",
                            mixed ? List.of(applicant, valid) : List.of(applicant)),
                    new ParticipationCriterionRow("SECTOR", "업종", "STATED", List.of(sector)));
            var rules = rows.stream().flatMap(r -> r.entries().stream()).map(ParticipationCriterionEntry::rule).toList();
            var guide = new ParticipationGuide(List.of(), rules, List.of(),
                    List.of(new ParticipationCategory("COMPANY_REQUIREMENTS", "신청 자격", rows)), mixed ? "READY" : "PARTIAL");
            var payload = new DocumentDetailPayload(List.of(), DocumentDetailPayload.empty("READY").submissionGuide(), guide, null);
            var filtered = payload.withoutUnconfirmedConditions();
            var result = filtered.participationGuide();
            assertThat(result.rewriteStatus()).isEqualTo(mixed ? "PARTIAL" : "UNAVAILABLE");
            assertThat(result.rules()).isEqualTo(mixed ? List.of(valid.rule()) : List.of());
            var updated = result.categories().getFirst().rows();
            assertThat(updated.getFirst().entries()).isEqualTo(mixed ? List.of(valid) : List.of());
            assertThat(updated.getLast().entries()).isEmpty();
            assertThat(updated.getLast().status()).isEqualTo("REVIEW_REQUIRED");
            assertThat(filtered.withoutUnconfirmedConditions()).isSameAs(filtered);
        }
    }

    private ParticipationCriterionEntry savedEntry(String text, String quote) {
        var rule = new ParticipationRule("BASIC", "신청 요건", text, null, null, List.of(), List.of(),
                List.of(), List.of(), List.of());
        return new ParticipationCriterionEntry(rule, null, null, List.of(), "VERIFIED", List.of(quote));
    }

    @Test void rejectsOldCacheWithWrongDocumentEvenThoughQuoteIsVerbatim() {
        var data = ParticipationConditionResolver.candidatesWithScopes("□ 신청서류\n사업자등록증 1부\n서약서 1부", List.of(), null);
        var input = ParticipationRewriteProjection.input(data.guide(), false, data.scopes());
        var source = input.availableSources().getFirst();
        var item = new Statement(List.of(source.id()), "BUSINESS_FORM", "사업자등록증을 제출할 수 있어야 합니다.", "",
                List.of("서약서 1부"), "ELIGIBILITY");
        var guide = ParticipationRewriteProjection.guide(data.guide(), input, new Response(List.of(item), List.of(), "READY"), "READY");
        assertThat(guide.rules()).isEmpty();
        assertThat(guide.rewriteStatus()).isEqualTo("UNAVAILABLE");
    }
}
