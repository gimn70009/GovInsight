package com.publicmonitor.backend.domain.analysis.web.dto;

import static org.assertj.core.api.Assertions.assertThat;

import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse;
import jakarta.validation.Validation;
import java.util.Collections;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;

class CompanyCapabilityContractTest {
    @Test
    void advisoryRequiresNoInventedApplicationDocumentsOrGaps() {
        var mapper = new ObjectMapper();
        var incoming = mapper.readValue("""
                {"sections":[{"title":"검토 사항","body":"공급 범위를 확인합니다."}],
                 "documentType":"BUSINESS_NOTICE","draftStatus":"STRATEGY_READY",
                 "draftReason":"사업 활용 방향을 검토합니다.","sourceAttachmentNames":[],
                 "templateSections":[],"draftSections":[],"preparationSchemaVersion":23,
                 "preparation":{"meetingAgenda":[],"eligibilityChecklist":[],"submissionDocuments":[],
                  "strategy":{"decision":"HOLD","decisionReason":"직접 지원이 불가능합니다.",
                  "recommendedProject":"설비 실증 준비","recommendedParticipation":"협업 범위를 확인합니다.",
                  "alternativeParticipation":"후속 공고를 확인합니다.","capabilityMatches":[],"criticalGaps":[],
                  "stopCriteria":[{"type":"INTERNAL_RECOMMENDATION","condition":"공급이 불가하면 중단합니다.",
                    "rationale":"협업 가능성을 먼저 확인합니다."}]}}}
                """, AnalysisResultRequest.Proposal.class);
        try (var factory = Validation.buildDefaultValidatorFactory()) {
            assertThat(factory.getValidator().validate(incoming)).isEmpty();
        }
        var saved = mapper.readValue(mapper.writeValueAsString(incoming),
                DocumentDetectionDetailResponse.Proposal.class);
        assertThat(saved.draftStatus()).isEqualTo("STRATEGY_READY");
        assertThat(saved.preparation().strategy().criticalGaps()).isEmpty();
    }

    @Test
    void proposalPlanSurvivesStorageAndIsOptionalForOlderStrategies() {
        var mapper = new ObjectMapper();
        var incoming = mapper.readValue("""
                {"keyPhrases":{"idea":["설비 점검 시점"],"actions":["참여 의사"]},
                 "plan":{"goal":"설비 점검 시점을 제안합니다.",
                         "steps":[{"title":"실증","detail":"현장 경보와 비교합니다."}],
                         "outcome":"다른 라인에 공급합니다.",
                         "roles":[{"participant":"제조기업","responsibility":"실증을 맡습니다.","discussion":"데이터 범위"}],
                         "writing":[{"title":"검증","detail":"실증 전후 경보를 비교합니다.",
                            "evaluationCriterion":"성과지표의 적정성"}],
                         "actions":[{"title":"검토","detail":"참여 의사를 확인합니다.",
                            "suggestedOwner":"사업개발","material":"참여 회신",
                            "completionCriterion":"실증 대상 설비를 명시한 회신을 받습니다."}]}}
                """, AnalysisResultRequest.StrategyOnePage.class);
        var outgoing = mapper.readValue(mapper.writeValueAsString(incoming),
                DocumentDetectionDetailResponse.StrategyOnePage.class);
        assertThat(outgoing.plan()).isEqualTo(incoming.plan());
        assertThat(outgoing.keyPhrases()).isEqualTo(incoming.keyPhrases());
        assertThat(outgoing.keyPhrases().idea()).containsExactly("설비 점검 시점");
        assertThat(mapper.readValue("{}", DocumentDetectionDetailResponse.StrategyOnePage.class).keyPhrases()).isNull();
        assertThat(outgoing.plan().actions().getFirst().suggestedOwner()).isEqualTo("사업개발");
        assertThat(outgoing.plan().actions().getFirst().completionCriterion()).contains("실증 대상 설비");
        assertThat(outgoing.plan().writing().getFirst().evaluationCriterion()).isEqualTo("성과지표의 적정성");
        var old = mapper.readValue("""
                {"writing":[{"title":"실증","detail":"기준과 비교합니다."}],
                 "actions":[{"title":"기술 검토","detail":"장비를 확인합니다.",
                 "suggestedOwner":"개발","material":"장비 목록"}]}
                """, ProposalPlan.class);
        assertThat(old.actions().getFirst().completionCriterion()).isNull();
        assertThat(old.writing().getFirst().evaluationCriterion()).isNull();
        assertThat(mapper.readValue("{}", DocumentDetectionDetailResponse.StrategyOnePage.class).plan()).isNull();
        try (var factory = Validation.buildDefaultValidatorFactory()) {
            var validator = factory.getValidator();
            assertThat(validator.validate(incoming.keyPhrases())).isEmpty();
            assertThat(validator.validateValue(ProposalKeyPhrases.class, "idea", List.of("가".repeat(41)))).isNotEmpty();
            assertThat(validator.validate(incoming.plan())).isEmpty();
            assertThat(validator.validateValue(ProposalPlan.class, "actions",
                    Collections.nCopies(5, incoming.plan().actions().getFirst()))).isEmpty();
            assertThat(validator.validateValue(ProposalPlan.class, "actions",
                    Collections.nCopies(6, incoming.plan().actions().getFirst()))).isNotEmpty();
        }
    }

    @Test
    void storedCompanyReferenceSurvivesTheInternalAndPublicContracts() {
        var mapper = new ObjectMapper();
        String json = """
                {"companyEvidenceId":"service:1",
                 "confirmedFact":"회사는 제조 AI 에이전트 설계·개발 서비스를 제공합니다.",
                 "strategicInterpretation":"공고의 제조 AI 실증 과업 설계에 활용합니다."}
                """;
        var incoming = mapper.readValue(json, AnalysisResultRequest.StrategyCapabilityMatch.class);
        String saved = mapper.writeValueAsString(incoming);
        var outgoing = mapper.readValue(saved, DocumentDetectionDetailResponse.StrategyCapabilityMatch.class);
        assertThat(outgoing.companyEvidenceId()).isEqualTo("service:1");
        assertThat(outgoing.confirmedFact()).isEqualTo(incoming.confirmedFact());
        assertThat(outgoing.strategicInterpretation()).isEqualTo(incoming.strategicInterpretation());
    }

    @Test
    void oldSavedFactsRemainReadableWithoutClaimingACompanyReference() {
        var legacy = new ObjectMapper().readValue("""
                {"confirmedFact":"공고에서 결산재무제표 제출을 요구합니다.",
                 "strategicInterpretation":"담당자가 제출 자료를 확인합니다."}
                """, DocumentDetectionDetailResponse.StrategyCapabilityMatch.class);
        assertThat(legacy.companyEvidenceId()).isNull();
        assertThat(legacy.confirmedFact()).contains("결산재무제표");
    }

    @Test
    void noRelatedCompanyCapabilityIsAllowedWithoutRelaxingMaximumCount() {
        try (var factory = Validation.buildDefaultValidatorFactory()) {
            var validator = factory.getValidator();
            assertThat(validator.validateValue(AnalysisResultRequest.StrategyOnePage.class,
                    "capabilityMatches", List.of())).isEmpty();
            assertThat(validator.validateValue(AnalysisResultRequest.StrategyOnePage.class,
                    "capabilityMatches", null)).isNotEmpty();
            assertThat(validator.validateValue(AnalysisResultRequest.StrategyOnePage.class,
                    "capabilityMatches", Collections.nCopies(5, null))).isNotEmpty();
        }
    }
}
