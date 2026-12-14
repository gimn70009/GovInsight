package com.publicmonitor.backend.domain.document.service;

import static org.assertj.core.api.Assertions.assertThat;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;

class RequirementSemanticsTest {
    @Test
    void preferenceDocumentsRetainTheirConditionalScope() {
        String text = """
                □ 우대사항
                가점을 받고자 하는 경우 아래 증빙서류를 제출해야 합니다.
                제출서류
                ① 기술인증 확인서
                ② 수출기업 지정 확인서
                □ 공통 제출서류
                ① 사업계획서
                """;
        var result = SubmissionDocumentResolver.resolve(text, List.of(), null);
        assertThat(result.documents()).anySatisfy(item -> {
            assertThat(item.title()).contains("기술인증 확인서");
            assertThat(item.requirementLevel()).isEqualTo("CONDITIONAL");
            assertThat(item.appliesTo()).contains("가점");
        });
        assertThat(SubmissionPreferenceScope.contains("사업계획서", text)).isFalse();
        assertThat(SubmissionPreferenceScope.contains("인증 확인서",
                "□ 가점 증빙서류\n인증 확인서\n□ 공통 제출서류\n인증 확인서")).isFalse();
    }

    @Test
    void adaptsSavedAutomaticMisclassificationsWithoutLosingSourceOrMutatingStoredJson() {
        String json = """
                {"preparation":{"meetingAgenda":[],"eligibilityChecklist":[
                {"title":"공고에서 요구하는 설립 또는 사업 운영 기간 충족 여부",
                 "source":{"sectionTitle":"신청자격 및 지원조건 자동 검수",
                   "excerpt":"설립 4년 미만인 경우 재무제표 대신 납세증명 제출"}}],
                "submissionDocuments":[{"title":"기술인증 확인서","requirementLevel":"MANDATORY",
                  "source":{"sectionTitle":"우대사항 증빙서류","excerpt":"기술인증 확인서"}}],
                "strategy":{"criticalGaps":[{"gap":"기술인증 확인서"},{"gap":"파트너 확보"}]}}}
                """;
        var mapper = new ObjectMapper();
        String adapted = PreparationCompatibility.normalize(json, mapper);
        var preparation = mapper.readTree(adapted).path("preparation");
        assertThat(preparation.path("eligibilityChecklist").size()).isZero();
        assertThat(preparation.path("submissionReviewNotes").get(0).asText()).contains("재무제표 대신 납세증명");
        assertThat(preparation.path("submissionDocuments").get(0).path("requirementLevel").asText()).isEqualTo("CONDITIONAL");
        assertThat(preparation.path("strategy").path("criticalGaps").size()).isEqualTo(1);
        assertThat(json).contains("MANDATORY");
        assertThat(PreparationCompatibility.normalize(adapted, mapper)).isEqualTo(adapted);
    }

    @Test
    void aDefinedLegalAliasDoesNotBecomeAnAdditionalQualification() {
        String original = "「국가를 당사자로 하는 계약에 관한 법률 시행령」 (이하 「국가계약법 시행령」이라 한다) 제12조 규정에 의한 자격을 갖춘 자";
        String text = "입찰자는 「국가를 당사자로 하는 계약에 관한 법률 시행령」 제12조의 자격을 갖춰야 합니다.";
        assertThat(ParticipationCompleteness.reviewReason(text, List.of(), List.of(original), "ELIGIBILITY")).isNull();
    }
}
