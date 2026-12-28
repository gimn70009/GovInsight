package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.*;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import tools.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import java.util.List;
import static com.publicmonitor.backend.domain.document.client.ParticipationRewriteContract.*;
import static org.assertj.core.api.Assertions.assertThat;

class ParticipationSourceRecoveryTest {
    private ParticipationGuide project(String body, Statement... statements) {
        var candidates = ParticipationConditionResolver.candidatesWithScopes(body, List.of(), null);
        var input = ParticipationRewriteProjection.input(candidates.guide(), false, candidates.scopes());
        return ParticipationRewriteProjection.guide(candidates.guide(), input,
                new Response(List.of(statements), List.of(), "PARTIAL", List.of(), java.util.Map.of(), true), "PARTIAL");
    }

    private List<ParticipationRule> visible(ParticipationGuide guide) {
        return guide.categories().stream().flatMap(c -> c.rows().stream()).flatMap(row -> row.entries().stream())
                .filter(e -> "VERIFIED".equals(e.displayStatus())).map(ParticipationCriterionEntry::rule).toList();
    }

    @Test void restoreOrdinalIdsOnlyWhenTheCompleteRequestMatches() {
        var a = DocumentAttachment.create(null, "A.hwpx", "https://example.org/a", "hwpx", null, 1L, null,
                "□ 신청자격\n중소기업", AttachmentParseStatus.COMPLETED, null);
        var b = DocumentAttachment.create(null, "B.hwpx", "https://example.org/b", "hwpx", null, 1L, null,
                "□ 신청자격\n소상공인", AttachmentParseStatus.COMPLETED, null);
        var mapper = new ObjectMapper();
        var service = new ParticipationRewriteService(null, null, mapper);
        try {
            var builder = new DocumentDetailSnapshotBuilder(null, null, null, service, null, mapper);
            var ordered = builder.candidates("", List.of(a, b), null, null);
            var input = ParticipationRewriteProjection.input(ordered.guide(), false, ordered.scopes());
            String saved = service.fingerprint(input.request());
            var restored = builder.candidates("", List.of(b, a), null, saved);
            assertThat(restored.guide().rules()).isEqualTo(ordered.guide().rules());
            var changed = builder.candidates("", List.of(b, a), null, "different-request");
            assertThat(changed.guide().rules()).isNotEqualTo(ordered.guide().rules());
        } finally {
            service.close();
        }
    }

    @Test void skipAdministrativeObligationsAndKeepOpenApplications() {
        assertThat(DocumentDetailSnapshotBuilder.informational("ADMINISTRATIVE", "특례 승인 공고")).isTrue();
        assertThat(DocumentDetailSnapshotBuilder.informational("REGULATION", "결산서 작성지침")).isTrue();
        assertThat(DocumentDetailSnapshotBuilder.informational("RESULT", "결과 및 추가 모집")).isFalse();
        assertThat(DocumentDetailSnapshotBuilder.informational("AWARD", "표창 신청")).isFalse();
    }

    @Test void previewFormDoesNotHideFullDocumentOrAdmitActualApplicationForm() {
        String body = "[PDF 4페이지 시각 판독]\n붙임2\n서식\n[문서 전체 텍스트 추출]\n"
                + "□ 참여대상\n광역\n① 광역 단독 참여\n기초\n② 기초 단독 참여\n* 협·단체와 컨소시엄 구성 가능\n"
                + "□ 사업예산\n총 10억원\n붙임1\n□ 참여대상\n① 서식 참여\n② 예시 참여";
        var rows = visible(project(body));
        assertThat(rows).hasSize(1);
        assertThat(rows.getFirst().details()).containsExactly("광역 ① 광역 단독 참여", "기초 ② 기초 단독 참여",
                "* 협·단체와 컨소시엄 구성 가능");
    }

    @Test void preserveTeamAndRepresentativeExceptionsOnlyWithinParticipantSection() {
        String body = "□ (참가 대상) 개인 또는 팀\nㅇ (대표 요건) 대표는 다음을 충족해야 함\n"
                + "- 국내 기관 소속 국적자\n※ 다른 팀원은 국적 무관\n"
                + "ㅇ (팀 구성인원) 대표 포함 최대 4명\nㅇ (트랙별 지원) 같은 트랙 중복 지원 불가\n"
                + "ㅇ (접수처) 연락처\n□ 제출서류\n신청서";
        var rows = visible(project(body));
        assertThat(rows).hasSize(3);
        assertThat(rows.getFirst().details()).containsExactly("국내 기관 소속 국적자", "※ 다른 팀원은 국적 무관");
        assertThat(rows.toString()).contains("최대 4명", "중복 지원 불가");
        assertThat(rows).allMatch(r -> !r.text().contains("접수처") && !r.details().toString().contains("접수처"));
    }

    @Test void recommendationIncludesBothEligibilityAndRestrictions() {
        var rows = visible(project("□ 신청(추천) 자격\nㅇ 연구책임자\nㅇ 지원기관 담당자\n"
                + "□ 재포상 금지\nㅇ 최근 3년 수상자\n□ 제출서류\n추천서"));
        assertThat(rows).extracting(ParticipationRule::section).containsExactlyInAnyOrder("BASIC", "EXCLUSION");
        assertThat(rows).flatExtracting(ParticipationRule::details).containsExactlyInAnyOrder("연구책임자", "지원기관 담당자", "최근 3년 수상자");
    }

    @Test void reviewedRevenueUsesOriginalNotUnverifiedAmount() {
        String quote = "□ (지원대상) ’24년 매출액 0원 초과 2억원 미만인 소상공인";
        var draft = new Statement(List.of("s0"), "REVENUE", "매출액은 5억원 미만이어야 합니다.", "", List.of(quote),
                "ELIGIBILITY", null, null, List.of(), true);
        var rows = visible(project(quote, draft));
        assertThat(rows).extracting(ParticipationRule::text).containsExactly("’24년 매출액 0원 초과 2억원 미만인 소상공인");
        assertThat(visible(project("□ (지원대상) 소상공인", draft))).isEmpty();
    }

    @Test void preserveMinimumConsortiumSizeWithoutApprovingAnIncorrectDraft() {
        String quote = "- 컨소시엄 구성 필수(주관·참여기관 포함 총 12개社 이상)";
        String body = "□ 지원 대상 및 조건\n○ 국내 중소기업\n" + quote;
        var draft = new Statement(List.of("s0"), "BUSINESS_FORM", "컨소시엄은 2개사 이상이어야 합니다.",
                "", List.of(quote), "ELIGIBILITY", null, null, List.of(), true);
        var rows = visible(project(body, draft));
        assertThat(rows).extracting(ParticipationRule::text).containsExactly("컨소시엄 구성 필수(주관·참여기관 포함 총 12개사 이상)");
        assertThat(visible(project(body + " 또는 단독 참여 가능", draft))).isEmpty();
    }

    @Test void incompleteOneOfTableRetainsAllAlternativesAndNotes() {
        String quote = "신청 ⏎ 자격\t다음 각호의 하나에 해당하는 기관만 신청할 수 있다. ⏎ ① 대학 ⏎ * 산학협력단 포함 ⏎ ② 법인 ⏎ ③ 직업소개사업자";
        var main = new Statement(List.of("s0"), "BUSINESS_FORM", "다음 중 하나에 해당하는 기관이 신청할 수 있습니다.",
                "", List.of(quote), "ELIGIBILITY", null, null);
        var review = new Statement(List.of("s0"), "BUSINESS_FORM", "법인도 신청할 수 있습니다.",
                "", List.of(quote), "ELIGIBILITY", null, null, List.of(), true);
        var rows = visible(project("□ 신청자격\n[표]\n" + quote + "\n[/표]", main, review));
        assertThat(rows).hasSize(1);
        assertThat(rows.getFirst().details()).containsExactly("① 대학", "* 산학협력단 포함", "② 법인", "③ 직업소개사업자");
    }

    @Test void attachOnlyAnExplicitSeriesOfProgramHeadings() {
        String quote = "□ 지원대상 : 전년도 수출액 100만불 이상 중소기업";
        var a = new RequirementSource("ATTACHMENT", "모집.pdf", "□ 지원대상", null, quote);
        var rule = new ParticipationRule("EVIDENCE", "원문", "", null, null, List.of(), List.of(), List.of(), List.of(), List.of(a));
        var index = new ParticipationScopeIndex();
        index.addDocument("① 성장지원\n□ 사업목적\n수출 활성화\n② 해외진출\n□ 사업목적\n판로 확대\n" + quote, List.of(rule));
        assertThat(index.explicitProgram(List.of(a), List.of(quote))).isEqualTo("해외진출");
        assertThat(index.explicitProgram(List.of(a), List.of("인용 불일치"))).isNull();
        var single = new ParticipationScopeIndex();
        single.addDocument("① 단일사업\n□ 사업목적\n내용\n" + quote, List.of(rule));
        assertThat(single.explicitProgram(List.of(a), List.of(quote))).isNull();
    }
}
