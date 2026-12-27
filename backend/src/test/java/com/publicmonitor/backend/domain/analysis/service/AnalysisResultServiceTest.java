package com.publicmonitor.backend.domain.analysis.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

import com.publicmonitor.backend.domain.analysis.entity.AnalysisEligibility;
import com.publicmonitor.backend.domain.analysis.entity.AnalysisFavorability;
import com.publicmonitor.backend.domain.analysis.entity.DocumentAnalysis;
import com.publicmonitor.backend.domain.analysis.entity.DocumentImportance;
import com.publicmonitor.backend.domain.analysis.entity.OpportunityDimensionType;
import com.publicmonitor.backend.domain.analysis.entity.OpportunityPriority;
import com.publicmonitor.backend.domain.analysis.repository.AnalysisDocumentDetectionRepository;
import com.publicmonitor.backend.domain.analysis.repository.DocumentAnalysisRepository;
import com.publicmonitor.backend.domain.analysis.web.dto.AnalysisResultRequest;
import com.publicmonitor.backend.domain.analysis.web.dto.AnalysisResultResponse;
import com.publicmonitor.backend.domain.analysis.web.dto.ProposalResultRequest;
import com.publicmonitor.backend.domain.analysis.web.dto.ProposalResultResponse;
import com.publicmonitor.backend.domain.document.entity.Document;
import com.publicmonitor.backend.domain.document.entity.DocumentChangeType;
import com.publicmonitor.backend.domain.document.entity.DocumentDetection;
import com.publicmonitor.backend.domain.document.entity.DocumentVersion;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRun;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRunSource;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRunStatus;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringSource;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringTriggerType;
import com.publicmonitor.backend.domain.monitoring.repository.MonitoringRunRepository;
import com.publicmonitor.backend.domain.report.event.ProposalCompletedEvent;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.test.util.ReflectionTestUtils;
import tools.jackson.databind.ObjectMapper;

@ExtendWith(MockitoExtension.class)
class AnalysisResultServiceTest {

    @Mock MonitoringRunRepository runRepository;
    @Mock AnalysisDocumentDetectionRepository detectionRepository;
    @Mock DocumentAnalysisRepository analysisRepository;
    @Mock ApplicationEventPublisher eventPublisher;
    @Mock com.publicmonitor.backend.domain.analysis.repository.AnalysisTaskRepository tasks;
    @Mock AnalysisTaskService taskService;
    @Mock com.publicmonitor.backend.domain.settings.service.EvaluationSettingsService evaluationSettings;

    private AnalysisResultService service;
    private MonitoringRun run;
    private DocumentDetection detection;

    @BeforeEach
    void setUp() {
        service = new AnalysisResultService(
                runRepository,
                detectionRepository,
                analysisRepository,
                new ObjectMapper(),
                Clock.fixed(Instant.parse("2026-08-21T01:00:00Z"), ZoneOffset.UTC),
                eventPublisher, tasks, taskService,
                evaluationSettings
        );
        MonitoringSource source = MonitoringSource.create(
                "산업통상부", "사업공고", null, "https://example.com", null, 3, true
        );
        ReflectionTestUtils.setField(source, "id", 1L);
        run = MonitoringRun.create(MonitoringTriggerType.MANUAL, 1, LocalDateTime.now());
        ReflectionTestUtils.setField(run, "id", 10L);
        ReflectionTestUtils.setField(run, "status", MonitoringRunStatus.COLLECTED);
        MonitoringRunSource runSource = MonitoringRunSource.create(run, source);
        ReflectionTestUtils.setField(runSource, "id", 20L);
        Document document = Document.create(source, "https://example.com/1", "1", LocalDateTime.now());
        ReflectionTestUtils.setField(document, "id", 30L);
        DocumentVersion version = DocumentVersion.create(
                document, 1, "지원사업", "본문", "a".repeat(64), null, 0, LocalDateTime.now()
        );
        ReflectionTestUtils.setField(version, "id", 40L);
        detection = DocumentDetection.create(
                runSource, document, version, DocumentChangeType.NEW_DOCUMENT, LocalDateTime.now()
        );
        ReflectionTestUtils.setField(detection, "id", 50L);
        given(runRepository.findForUpdate(10L)).willReturn(Optional.of(run));
        given(detectionRepository.findById(50L)).willReturn(Optional.of(detection));
    }

    @ParameterizedTest
    @CsvSource({
            "business-type-v2-notice-activity, RESULT, ADOPTION",
            "business-type-v4-opinion-notice, GENERAL, ADVISORY",
            "business-type-v5-service-notices, RESULT, WORKFORCE",
            "business-type-v6-contest-support, CONTEST, RND",
            "business-type-v7-planning-surveys, GENERAL, RND"
    })
    void 검증에서_제외된_사업유형의_후보와_사유도_분석_JSON에_저장한다(String version, String noticeKind, String candidateType) {
        given(analysisRepository.findByDocumentVersionIdForUpdate(40L)).willReturn(Optional.empty());
        var mapper = new ObjectMapper();
        var payload = mapper.valueToTree(request());
        var summary = mapper.createObjectNode();
        summary.put("purpose", "지원 활동을 확인했습니다.");
        summary.put("supportScale", "지원규모는 원문을 확인합니다.");
        summary.put("applicationDeadline", "접수기한은 원문을 확인합니다.");
        summary.put("eligibility", "지원대상은 원문을 확인합니다.");
        summary.put("requiredPartner", "협력기관은 원문을 확인합니다.");
        var risks = summary.putArray("legalRisks");
        for (String type : LegalReviewPolicy.TYPES) {
            risks.addObject().put("type", type).put("status", "NOT_FOUND").put("summary", "확인된 위험 근거가 없습니다.");
        }
        summary.putNull("businessType");
        summary.putObject("businessTypeReview").put("validatorVersion", version)
                .put("candidateType", candidateType).put("reason", "NOTICE_" + noticeKind).put("noticeKind", noticeKind);
        try (var factory = jakarta.validation.Validation.buildDefaultValidatorFactory()) {
            var review = mapper.treeToValue(summary.path("businessTypeReview"), AnalysisResultRequest.BusinessTypeReview.class);
            assertThat(factory.getValidator().validate(review)).isEmpty();
            assertThat(factory.getValidator().validateValue(AnalysisResultRequest.BusinessTypeReview.class,
                    "noticeKind", "UNKNOWN")).isNotEmpty();
        }
        ((tools.jackson.databind.node.ObjectNode) payload.path("results").get(0)).set("comparisonSummary", summary);
        service.receive(mapper.treeToValue(payload, AnalysisResultRequest.class));
        var captor = ArgumentCaptor.forClass(DocumentAnalysis.class);
        verify(analysisRepository).save(captor.capture());
        var saved = mapper.readTree(captor.getValue().getComparisonSummary());
        assertThat(saved.path("businessType").isNull()).isTrue();
        assertThat(saved.path("businessTypeReview").path("reason").asString()).isEqualTo("NOTICE_" + noticeKind);
        assertThat(saved.path("businessTypeReview").path("candidateType").asString()).isEqualTo(candidateType);
        assertThat(saved.path("legalRisks").size()).isEqualTo(5);
    }

    @Test
    void preserveSeparateNewApplicationAndConditionalEditTimes() {
        given(analysisRepository.findByDocumentVersionIdForUpdate(40L)).willReturn(Optional.empty());
        var mapper = new ObjectMapper();
        var payload = mapper.valueToTree(request());
        var summary = ((tools.jackson.databind.node.ObjectNode) payload.path("results").get(0))
                .putObject("comparisonSummary");
        summary.put("applicationDeadline", "온라인 접수 마감은 18시입니다.");
        summary.put("purpose", "시제품 사업화를 지원합니다.");
        summary.put("eligibility", "중소기업이 신청합니다.");
        summary.put("requiredPartner", "협력 기업이 필요합니다.");
        summary.put("supportScale", "지원규모는 원문을 확인합니다.");
        var risks = summary.putArray("legalRisks");
        for (String type : LegalReviewPolicy.TYPES) {
            risks.addObject().put("type", type).put("status", "NOT_FOUND").put("summary", "확인된 위험 근거가 없습니다.");
        }
        summary.set("applicationSchedule", mapper.readTree("""
                {
                  "status":"UPCOMING","startDate":"2027-01-11","startTime":"09:00:00",
                  "endDate":"2027-01-22","endTime":"18:00:00","editDeadlineDate":"2027-01-22",
                  "editDeadlineTime":"20:00:00","requiresPriorSave":true,"earlyClosurePossible":false}
                """));
        service.receive(mapper.treeToValue(payload, AnalysisResultRequest.class));
        var captor = ArgumentCaptor.forClass(DocumentAnalysis.class);
        verify(analysisRepository).save(captor.capture());
        var saved = mapper.readTree(captor.getValue().getComparisonSummary()).path("applicationSchedule");
        assertThat(saved.path("startDate").asString()).isEqualTo("2027-01-11");
        assertThat(saved.path("endTime").asString()).startsWith("18:00");
        assertThat(saved.path("editDeadlineTime").asString()).startsWith("20:00");
        assertThat(saved.path("requiresPriorSave").asBoolean()).isTrue();
    }

    @Test
    void 분석_결과를_문서_버전에_저장한다() {
        given(analysisRepository.findByDocumentVersionIdForUpdate(40L)).willReturn(Optional.empty());

        AnalysisResultResponse response = service.receive(request());

        ArgumentCaptor<DocumentAnalysis> captor = ArgumentCaptor.forClass(DocumentAnalysis.class);
        verify(analysisRepository).save(captor.capture());
        assertThat(captor.getValue().getSummary()).contains("지원사업");
        assertThat(captor.getValue().getKeyPoints()).contains("신청 기한");
        assertThat(captor.getValue().getImportance()).isEqualTo(DocumentImportance.HIGH);
        assertThat(captor.getValue().getEligibility()).isEqualTo(AnalysisEligibility.REVIEW_REQUIRED);
        assertThat(captor.getValue().getFavorableOrNot()).isEqualTo(AnalysisFavorability.NOT_APPLICABLE);
        assertThat(captor.getValue().getProposalDirection())
                .contains("sections", "핵심 판단", "제조 AI");
        assertThat(captor.getValue().getOpportunityScore()).isEqualTo(75);
        assertThat(captor.getValue().getOpportunityPriority()).isEqualTo(OpportunityPriority.HIGH);
        assertThat(captor.getValue().getOpportunityRankingVersion()).isEqualTo(DocumentAnalysis.OPPORTUNITY_RANKING_VERSION);
        assertThat(captor.getValue().getOpportunityAssessment())
                .contains("COMPANY_FIT", "URGENCY");
        assertThat(response.storedAnalysisCount()).isEqualTo(1);
        assertThat(response.duplicateAnalysisCount()).isZero();
    }

    @ParameterizedTest
    @CsvSource({"1,1,73", "3,0,30"})
    void 새_설정은_재평가하고_늦게_도착한_이전_설정은_덮어쓰지_않는다(long previousRevision, int stored, int score) throws Exception {
        var mapper = new ObjectMapper();
        var existing = DocumentAnalysis.create(detection.getDocumentVersion(), "기존 분석", "[]",
                DocumentImportance.LOW, "기존 근거", AnalysisEligibility.REVIEW_REQUIRED,
                AnalysisFavorability.NOT_APPLICABLE, "{}", 30, OpportunityPriority.LOW,
                "{\"settingsRevision\":" + previousRevision + "}", "[]", "old-model", LocalDateTime.now());
        given(analysisRepository.findByDocumentVersionIdForUpdate(40L)).willReturn(Optional.of(existing));
        try (var input = new org.springframework.core.io.ClassPathResource("opportunity-settings-defaults.json").getInputStream()) {
            var data = mapper.readTree(input);
            ((tools.jackson.databind.node.ObjectNode) data.path("criteria")).put("preset", "GROWTH");
            given(evaluationSettings.revision(2)).willReturn(mapper.treeToValue(data,
                    com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsData.class));
        }
        var payload = mapper.valueToTree(request());
        ((tools.jackson.databind.node.ObjectNode) payload.path("results").get(0).path("opportunity"))
                .put("settingsRevision", 2);
        var response = service.receive(mapper.treeToValue(payload, AnalysisResultRequest.class));
        assertThat(response.storedAnalysisCount()).isEqualTo(stored);
        assertThat(existing.getOpportunityScore()).isEqualTo(score);
        assertThat(mapper.readTree(existing.getOpportunityAssessment()).path("settingsRevision").asLong())
                .isEqualTo(stored == 1 ? 2 : previousRevision);
        if (stored == 1) assertThat(existing.getOpportunityAssessment()).contains("GROWTH");
        else assertThat(existing.getSummary()).isEqualTo("기존 분석");
    }

    @Test
    void recoveryRefreshPersistsEvidenceWithSamePolicy() {
        var existing = DocumentAnalysis.create(detection.getDocumentVersion(), "기존 분석", "[]",
                DocumentImportance.LOW, "기존 근거", AnalysisEligibility.REVIEW_REQUIRED,
                AnalysisFavorability.NOT_APPLICABLE, "{}", 30, OpportunityPriority.LOW,
                "{\"settingsRevision\":0,\"scoringPolicyVersion\":%d}".formatted(
                        OpportunitySettingsMetadata.CURRENT_SCORING_POLICY_VERSION), "[]", "old-model", LocalDateTime.now());
        given(analysisRepository.findByDocumentVersionIdForUpdate(40L)).willReturn(Optional.of(existing));
        detection.planExistingAnalysis(true);
        var mapper = new ObjectMapper();
        var payload = mapper.valueToTree(request());
        ((tools.jackson.databind.node.ObjectNode) payload.path("results").get(0).path("opportunity"))
                .put("scoringPolicyVersion", OpportunitySettingsMetadata.CURRENT_SCORING_POLICY_VERSION)
                .putObject("scoringEvidence").put("key", "verified");
        assertThat(service.receive(mapper.treeToValue(payload, AnalysisResultRequest.class)).storedAnalysisCount()).isOne();
        assertThat(OpportunitySettingsMetadata.matchingEvidence(existing.getOpportunityAssessment(), 0, mapper)
                .path("key").asString()).isEqualTo("verified");
    }

    @Test
    void forcedRefreshReplacesSamePolicyExactlyOnce() {
        var existing = DocumentAnalysis.create(detection.getDocumentVersion(), "기존 분석", "[]",
                DocumentImportance.LOW, "기존 근거", AnalysisEligibility.REVIEW_REQUIRED,
                AnalysisFavorability.NEUTRAL, "{}", 30, OpportunityPriority.LOW,
                "{}", "[]", "old-model", LocalDateTime.now());
        ReflectionTestUtils.setField(run, "reanalysisEnabled", true);
        detection.planExistingAnalysis(true);
        given(analysisRepository.findByDocumentVersionIdForUpdate(40L)).willReturn(Optional.of(existing));
        assertThat(service.receive(request()).storedAnalysisCount()).isEqualTo(1);
        assertThat(existing.getSummary()).contains("지원사업");
        assertThat(existing.getOpportunityScore()).isEqualTo(75);
        assertThat(detection.getAnalysisAction()).isEqualTo(com.publicmonitor.backend.domain.document.entity.AnalysisAction.REANALYZED);
        assertThat(service.receive(request()).duplicateAnalysisCount()).isEqualTo(1);
    }

    @Test
    void 같은_문서_버전의_분석_결과는_중복_저장하지_않는다() {
        DocumentAnalysis existing = DocumentAnalysis.create(detection.getDocumentVersion(), "기존 분석", "[]",
                DocumentImportance.LOW, "기존 근거", AnalysisEligibility.REVIEW_REQUIRED,
                AnalysisFavorability.NOT_APPLICABLE, "{}", 30, OpportunityPriority.LOW,
                "{\"dimensions\":[{\"type\":\"COMPANY_FIT\",\"score\":30}]}", "[]", "old-model", LocalDateTime.now());
        given(analysisRepository.findByDocumentVersionIdForUpdate(40L)).willReturn(Optional.of(existing));

        AnalysisResultResponse response = service.receive(request());

        assertThat(response.storedAnalysisCount()).isZero();
        assertThat(response.duplicateAnalysisCount()).isEqualTo(1);
        assertThat(existing.getOpportunityScore()).isEqualTo(30);
        assertThat(existing.getOpportunityPriority()).isEqualTo(OpportunityPriority.LOW);
        assertThat(existing.getOpportunityRankingVersion()).isEqualTo(DocumentAnalysis.OPPORTUNITY_RANKING_VERSION);
    }

    @ParameterizedTest
    @CsvSource({"0,0,1,1", "0,1,1,0", "0,1,0,0", "2,0,1,1", "2,1,1,0", "2,1,0,0"})
    void 같은_설정의_새_채점만_교체하고_중복과_이전_정책은_보존한다(
            long revision, int previousPolicy, int incomingPolicy, int stored
    ) throws Exception {
        var mapper = new ObjectMapper();
        var existing = DocumentAnalysis.create(detection.getDocumentVersion(), "기존 분석", "[]",
                DocumentImportance.LOW, "기존 근거", AnalysisEligibility.REVIEW_REQUIRED,
                AnalysisFavorability.NOT_APPLICABLE, "{}", 30, OpportunityPriority.LOW,
                "{\"settingsRevision\":" + revision + ",\"scoringPolicyVersion\":" + previousPolicy + "}",
                "[]", "old-model", LocalDateTime.now());
        existing.updateComparisonSummary("{\"purpose\":\"기존 목적\"}");
        given(analysisRepository.findByDocumentVersionIdForUpdate(40L)).willReturn(Optional.of(existing));
        var payload = mapper.valueToTree(request());
        ((tools.jackson.databind.node.ObjectNode) payload.path("results").get(0).path("opportunity"))
                .put("settingsRevision", revision).put("scoringPolicyVersion", incomingPolicy);

        var response = service.receive(mapper.treeToValue(payload, AnalysisResultRequest.class));

        assertThat(response.storedAnalysisCount()).isEqualTo(stored);
        assertThat(response.duplicateAnalysisCount()).isEqualTo(1 - stored);
        assertThat(mapper.readTree(existing.getOpportunityAssessment()).path("scoringPolicyVersion").asInt())
                .isEqualTo(stored == 1 ? incomingPolicy : previousPolicy);
        assertThat(existing.getSummary()).isEqualTo(stored == 1 ? request().results().getFirst().summary() : "기존 분석");
        if (incomingPolicy < previousPolicy) {
            assertThat(existing.getComparisonSummary()).isEqualTo("{\"purpose\":\"기존 목적\"}");
        }
    }

    @Test
    void 기존_사업제안_스키마는_새_분석_결과로_교체한다() {
        DocumentAnalysis existing = mock(DocumentAnalysis.class);
        given(existing.requiresProposalSchemaUpgrade()).willReturn(true);
        given(analysisRepository.findByDocumentVersionIdForUpdate(40L)).willReturn(Optional.of(existing));

        AnalysisResultResponse response = service.receive(request());

        verify(existing).replaceAnalysis(
                any(), any(), any(), any(), any(), any(), any(),
                any(), any(), any(), any(), any(), any()
        );
        verify(analysisRepository, never()).save(any());
        assertThat(response.storedAnalysisCount()).isEqualTo(1);
        assertThat(response.duplicateAnalysisCount()).isZero();
    }

    @Test
    void 분석이_전부_실패하면_보고서_생성_이벤트를_발행하지_않는다() {
        detection.planExistingAnalysis(true);
        AnalysisResultRequest failedRequest = new AnalysisResultRequest(
                10L,
                UUID.fromString("3ed1132b-8d61-45d9-bfab-06c1ed96f202"),
                List.of(),
                List.of(new AnalysisResultRequest.AnalysisFailure(
                        50L,
                        30L,
                        40L,
                        "AI 모델 응답 시간이 초과되었습니다."
                ))
        );

        AnalysisResultResponse response = service.receive(failedRequest);

        assertThat(response.storedAnalysisCount()).isZero();
        assertThat(response.failedAnalysisCount()).isEqualTo(1);
        assertThat(detection.getAnalysisAction()).isEqualTo(com.publicmonitor.backend.domain.document.entity.AnalysisAction.REANALYSIS_FAILED);
        org.mockito.Mockito.verifyNoInteractions(analysisRepository);
        verify(eventPublisher, never()).publishEvent(any(ProposalCompletedEvent.class));
    }

    @org.junit.jupiter.params.ParameterizedTest
    @org.junit.jupiter.params.provider.ValueSource(booleans = {true, false})
    void 먼저_저장된_분석에_사업_제안만_갱신한다(boolean partial) {
        DocumentAnalysis existing = mock(DocumentAnalysis.class);
        given(analysisRepository.findByDocumentVersionId(40L)).willReturn(Optional.of(existing));
        ProposalResultRequest proposalRequest = new ProposalResultRequest(
                10L,
                UUID.fromString("3ed1132b-8d61-45d9-bfab-06c1ed96f202"),
                List.of(new ProposalResultRequest.ProposalUpdate(
                        50L,
                        30L,
                        40L,
                        new AnalysisResultRequest.Proposal(List.of(
                                new AnalysisResultRequest.Section(
                                        "핵심 판단",
                                        "사업 제안 결과를 별도 백그라운드 단계에서 생성했습니다."
                                )
                        )),
                        List.of("get_document_content", "build_proposal_preparation")
                )), partial
        );

        ProposalResultResponse response = service.receiveProposal(proposalRequest);

        verify(existing).updateProposal(any(), any(), any());
        if (partial) verify(eventPublisher, never()).publishEvent(any(ProposalCompletedEvent.class));
        else verify(eventPublisher).publishEvent(any(ProposalCompletedEvent.class));
        assertThat(response.updatedProposalCount()).isEqualTo(1);
    }

    @Test
    void legalOnlyDeliveryPreservesAnalysisAndOtherFindingsAndIsIdempotent() {
        DocumentAnalysis existing = mock(DocumentAnalysis.class);
        var saved = new java.util.concurrent.atomic.AtomicReference<>("{\"purpose\":\"원래 사업 목적\",\"legalRisks\":[{\"type\":\"CONFIDENTIALITY\",\"status\":\"CAUTION\",\"summary\":\"비밀정보 조건 확인\"}]}");
        given(existing.getComparisonSummary()).willAnswer(call -> saved.get());
        org.mockito.Mockito.doAnswer(call -> { saved.set(call.getArgument(0)); return null; })
                .when(existing).updateComparisonSummary(any());
        given(analysisRepository.findByDocumentVersionId(40L)).willReturn(Optional.of(existing));
        var delivered = new AnalysisResultRequest(10L, UUID.randomUUID(), List.of(), List.of(), List.of(
                new AnalysisResultRequest.LegalReviewResult(detection.getId(), detection.getDocument().getId(), 40L, List.of(
                        new AnalysisResultRequest.LegalRiskFinding("DUPLICATE_SUPPORT", "RESTRICTION_FOUND",
                                "동일 과제의 중복지원이 제한됩니다.", "동일 과제 중복지원 금지", null)))));
        assertThat(delivered.hasResult()).isTrue();
        service.receive(delivered);
        String first = saved.get();
        service.receive(delivered);
        assertThat(saved.get()).isEqualTo(first).contains("원래 사업 목적", "비밀정보 조건 확인", "legalReviewVersion", "legalReviewedAt");
        verify(existing, never()).replaceAnalysis(any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any());
        verify(existing, never()).updateSimilarity(any(), any(), any());
        verify(existing, org.mockito.Mockito.times(1)).updateComparisonSummary(any());
    }

    private AnalysisResultRequest.OpportunityDimension opportunityDimension(
            OpportunityDimensionType type,
            int score
    ) {
        return new AnalysisResultRequest.OpportunityDimension(
                type,
                score,
                "공고 원문과 회사 프로필을 기준으로 산정한 평가 근거입니다."
        );
    }

    private AnalysisResultRequest request() {
        return new AnalysisResultRequest(
                10L,
                UUID.fromString("3ed1132b-8d61-45d9-bfab-06c1ed96f202"),
                List.of(new AnalysisResultRequest.AnalysisResult(
                        50L,
                        30L,
                        40L,
                        "지원사업의 신청 기한과 대상을 정리한 분석 결과입니다.",
                        List.of("신청 기한 확인", "지원 대상 검토"),
                        DocumentImportance.HIGH,
                        "접수 기한이 있어 빠른 검토가 필요합니다.",
                        AnalysisEligibility.REVIEW_REQUIRED,
                        AnalysisFavorability.NOT_APPLICABLE,
                        new AnalysisResultRequest.Proposal(List.of(
                                new AnalysisResultRequest.Section(
                                        "핵심 판단",
                                        "제조 AI 기술을 활용한 사업 제안 가능성을 검토합니다."
                                )
                        )),
                        new AnalysisResultRequest.Opportunity(List.of(
                                opportunityDimension(OpportunityDimensionType.COMPANY_FIT, 80),
                                opportunityDimension(OpportunityDimensionType.BUSINESS_VALUE, 70),
                                opportunityDimension(OpportunityDimensionType.FEASIBILITY, 60),
                                opportunityDimension(OpportunityDimensionType.URGENCY, 90)
                        )),
                        List.of("get_document_content"),
                        "gpt-5-mini"
                )),
                List.of()
        );
    }
}
