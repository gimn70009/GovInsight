package com.publicmonitor.backend.domain.analysis.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;

import com.publicmonitor.backend.domain.analysis.repository.AnalysisDocumentDetectionRepository;
import com.publicmonitor.backend.domain.analysis.repository.AnalysisDocumentVersionRepository;
import com.publicmonitor.backend.domain.analysis.repository.DocumentAnalysisRepository;
import com.publicmonitor.backend.domain.analysis.entity.AnalysisEligibility;
import com.publicmonitor.backend.domain.analysis.entity.DocumentAnalysis;
import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.Document;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.entity.DocumentChangeType;
import com.publicmonitor.backend.domain.document.entity.DocumentDetection;
import com.publicmonitor.backend.domain.document.entity.DocumentVersion;
import com.publicmonitor.backend.domain.document.repository.DocumentAttachmentRepository;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRun;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRunSource;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringSource;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringTriggerType;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

@ExtendWith(MockitoExtension.class)
class AnalysisJobRequestServiceTest {

    @Mock AnalysisDocumentDetectionRepository detectionRepository;
    @Mock DocumentAttachmentRepository attachmentRepository;
    @Mock AnalysisDocumentVersionRepository versionRepository;
    @Mock DocumentAnalysisRepository analysisRepository;
    @Mock com.publicmonitor.backend.domain.settings.service.EvaluationSettingsService evaluationSettings;

    private AnalysisJobRequestService service;
    private Document document;
    private MonitoringRunSource runSource;

    @BeforeEach
    void setUp() {
        service = new AnalysisJobRequestService(
                detectionRepository,
                attachmentRepository,
                versionRepository,
                analysisRepository,
                evaluationSettings,
                new tools.jackson.databind.ObjectMapper()
        );
        MonitoringSource source = MonitoringSource.create(
                "과학기술정보통신부", "사업공고", null, "https://example.com", null, 3, true
        );
        ReflectionTestUtils.setField(source, "id", 1L);
        MonitoringRun run = MonitoringRun.create(MonitoringTriggerType.MANUAL, 1, LocalDateTime.now());
        ReflectionTestUtils.setField(run, "id", 10L);
        runSource = MonitoringRunSource.create(run, source);
        ReflectionTestUtils.setField(runSource, "id", 20L);
        document = Document.create(source, "https://example.com/notice/1", "1", LocalDateTime.now());
        ReflectionTestUtils.setField(document, "id", 100L);
    }

    @Test
    void 설정이_바뀌면_내용이_같아도_전체_재평가하고_요청_스냅샷을_보존한다() throws Exception {
        var mapper = new tools.jackson.databind.ObjectMapper();
        com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsData data;
        try (var input = new org.springframework.core.io.ClassPathResource("opportunity-settings-defaults.json").getInputStream()) {
            data = mapper.readValue(input, com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsData.class);
        }
        var snapshot = new com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsSnapshot(2, data);
        given(evaluationSettings.currentSnapshot()).willReturn(snapshot);
        DocumentVersion version = version(1, 200L, "기존 공고", "원문은 그대로입니다.");
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection(version, 300L, DocumentChangeType.UNCHANGED_DOCUMENT)));
        DocumentAnalysis analysis = mock(DocumentAnalysis.class);
        given(analysis.getOpportunityAssessment()).willReturn("{\"settingsRevision\":1}");
        given(analysisRepository.findByDocumentVersionId(200L)).willReturn(Optional.of(analysis));

        var request = service.prepare(10L).orElseThrow();
        assertThat(request.documents().getFirst().analysisScope()).isEqualTo("FULL");
        assertThat(request.evaluationSettings()).isEqualTo(snapshot);
        assertThat(request.withJobId(java.util.UUID.randomUUID().toString()).evaluationSettings()).isEqualTo(snapshot);
    }

    @Test
    void 신규_문서와_완료된_첨부파일_텍스트를_분석_요청으로_변환한다() {
        DocumentVersion version = version(1, 200L, "신규 공고", "게시글 본문");
        DocumentDetection detection = detection(version, 300L, DocumentChangeType.NEW_DOCUMENT);
        DocumentAttachment completed = attachment(version, 400L, AttachmentParseStatus.COMPLETED, "첨부 본문");
        DocumentAttachment failed = attachment(version, 401L, AttachmentParseStatus.FAILED, null);

        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection));
        given(attachmentRepository.findAllByDocumentVersionId(200L)).willReturn(List.of(completed, failed));

        var request = service.prepare(10L).orElseThrow();

        assertThat(request.runId()).isEqualTo(10L);
        assertThat(request.documents()).singleElement().satisfies(item -> {
            assertThat(item.detectionId()).isEqualTo(300L);
            assertThat(item.changeType()).isEqualTo(DocumentChangeType.NEW_DOCUMENT);
            assertThat(item.organizationName()).isEqualTo("과학기술정보통신부");
            assertThat(item.attachments()).hasSize(2);
            assertThat(item.attachments().get(1).attachmentId()).isEqualTo(401L);
            assertThat(item.attachments().get(1).extractedText()).isNull();
            assertThat(item.attachments().getFirst()).satisfies(attachment -> {
                assertThat(attachment.attachmentId()).isEqualTo(400L);
                assertThat(attachment.extractedText()).isEqualTo("첨부 본문");
            });
            assertThat(item.previousVersion()).isNull();
        });
    }

    @org.junit.jupiter.params.ParameterizedTest
    @org.junit.jupiter.params.provider.ValueSource(longs = {0, 2})
    void 같은_설정의_이전_채점_정책은_전체_재평가하고_완료하면_재사용한다(long revision) throws Exception {
        var mapper = new tools.jackson.databind.ObjectMapper();
        try (var input = new org.springframework.core.io.ClassPathResource("opportunity-settings-defaults.json").getInputStream()) {
            var data = mapper.readValue(input, com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsData.class);
            given(evaluationSettings.currentSnapshot()).willReturn(
                    new com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsSnapshot(revision, data));
        }
        var version = version(1, 200L, "기존 공고", "변경 없는 공고 본문입니다.");
        var unchanged = detection(version, 300L, DocumentChangeType.UNCHANGED_DOCUMENT);
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(unchanged));
        var analysis = mock(DocumentAnalysis.class);
        given(analysis.getOpportunityAssessment()).willReturn("{\"settingsRevision\":" + revision + "}");
        given(analysisRepository.findByDocumentVersionId(200L)).willReturn(Optional.of(analysis));

        assertThat(service.prepare(10L).orElseThrow().documents().getFirst().analysisScope()).isEqualTo("FULL");

        given(analysis.getOpportunityAssessment()).willReturn("{\"settingsRevision\":" + revision + ",\"scoringPolicyVersion\":1}");
        given(analysis.getComparisonSummary()).willReturn(mapper.writeValueAsString(java.util.Map.of(
                "legalReviewVersion", 2,
                "legalRisks", LegalReviewPolicy.TYPES.stream().map(type -> java.util.Map.of(
                        "type", type, "status", "NOT_FOUND", "summary", "관련 제한 없음"
                )).toList()
        )));
        assertThat(service.prepare(10L)).isEmpty();
        assertThat(unchanged.getAnalysisAction()).isEqualTo(com.publicmonitor.backend.domain.document.entity.AnalysisAction.REUSED);

        if (revision > 0) {
            given(analysis.getEligibility()).willReturn(AnalysisEligibility.REVIEW_REQUIRED);
            assertThat(service.prepare(10L).orElseThrow().documents().getFirst().analysisScope()).isEqualTo("FULL");
        } else {
            assertThat(service.prepare(10L)).isEmpty();
        }
        given(analysis.getOpportunityAssessment()).willReturn("{\"settingsRevision\":" + revision + ",\"scoringPolicyVersion\":2}");
        given(analysis.getProposalDirection()).willReturn("{\"documentType\":\"GENERAL_NOTICE\"}");
        assertThat(service.prepare(10L)).isEmpty();
        for (String type : List.of("PROPOSAL_REQUEST", "BUSINESS_NOTICE")) {
            given(analysis.getProposalDirection()).willReturn("{\"documentType\":\"" + type + "\"}");
            if (revision > 0) {
                assertThat(service.prepare(10L).orElseThrow().documents().getFirst().analysisScope()).isEqualTo("FULL");
            } else {
                assertThat(service.prepare(10L)).isEmpty();
            }
        }
        given(analysis.getOpportunityAssessment()).willReturn("{\"settingsRevision\":" + revision + ",\"scoringPolicyVersion\":3}");
        assertThat(service.prepare(10L)).isEmpty();

        given(analysis.getComparisonSummary()).willReturn(null);
        assertThat(service.prepare(10L).orElseThrow().documents().getFirst().analysisScope()).isEqualTo("LEGAL_ONLY");
    }

    @Test
    void 최초_저장_전에도_화면의_기본값을_전달하고_구형_분석을_갱신한다() {
        var mapper = new tools.jackson.databind.ObjectMapper();
        var defaultSettings = new com.publicmonitor.backend.domain.settings.service.EvaluationSettingsService(
                mock(com.publicmonitor.backend.domain.settings.repository.EvaluationSettingsRepository.class),
                mock(com.publicmonitor.backend.domain.settings.repository.EvaluationSettingsRevisionRepository.class), mapper);
        var defaultService = new AnalysisJobRequestService(detectionRepository, attachmentRepository,
                versionRepository, analysisRepository, defaultSettings, mapper);
        var version = version(1, 200L, "기존 공고", "설정 저장 전에 수집한 공고입니다.");
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection(version, 300L, DocumentChangeType.UNCHANGED_DOCUMENT)));
        var analysis = mock(DocumentAnalysis.class);
        given(analysis.getOpportunityAssessment()).willReturn("{\"settingsRevision\":0,\"scoringPolicyVersion\":0}");
        given(analysisRepository.findByDocumentVersionId(200L)).willReturn(Optional.of(analysis));

        var request = defaultService.prepare(10L).orElseThrow();
        var snapshot = request.evaluationSettings();
        assertThat(snapshot.revision()).isZero();
        assertThat(snapshot.data()).isEqualTo(defaultSettings.find().data());
        assertThat(snapshot.data().criteria().preparationDays()).isEqualTo(14);
        assertThat(snapshot.data().criteria().urgencyDays()).isEqualTo(7);
        assertThat(request.documents().getFirst().analysisScope()).isEqualTo("FULL");
        assertThat(mapper.valueToTree(request).path("evaluationSettings").path("revision").asLong(-1)).isZero();
    }

    @Test
    void 법률_결과가_누락된_변경없는_문서는_다시_요청한다() {
        DocumentVersion version = version(1, 200L, "기존 공고", "게시글 본문");
        DocumentDetection detection = detection(version, 300L, DocumentChangeType.UNCHANGED_DOCUMENT);
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection));
        DocumentAnalysis analysis = mock(DocumentAnalysis.class);
        given(analysis.getOpportunityAssessment()).willReturn("{\"scoringPolicyVersion\":1}");
        given(analysis.requiresProposalSchemaUpgrade()).willReturn(false);
        given(analysisRepository.findByDocumentVersionId(200L)).willReturn(Optional.of(analysis));

        var prepared = service.prepare(10L).orElseThrow().documents().getFirst();
        assertThat(prepared.analysisScope()).isEqualTo("LEGAL_ONLY");
        assertThat(prepared.legalReviewTypes()).containsExactlyElementsOf(LegalReviewPolicy.TYPES);
    }

    @org.junit.jupiter.params.ParameterizedTest
    @org.junit.jupiter.params.provider.CsvSource({"1,false,true", "21,false,true", "22,false,true", "23,false,false", "23,true,true"})
    void completedExclusionIsReusedWhileOldOrFailedPreparationIsRetried(
            int schemaVersion, boolean generationFailed, boolean requiresAnalysis
    ) {
        DocumentVersion version = version(1, 200L, "기존 사업공고", "게시글 본문");
        DocumentDetection detection = detection(version, 300L, DocumentChangeType.UNCHANGED_DOCUMENT);
        DocumentAnalysis analysis = mock(DocumentAnalysis.class, org.mockito.Mockito.CALLS_REAL_METHODS);
        var mapper = new tools.jackson.databind.ObjectMapper();
        var proposal = mapper.readValue("""
                {"sections":[],"documentType":"PROPOSAL_REQUEST","draftStatus":"REVIEW_REQUIRED",
                 "draftReason":"회사 적합도는 40점으로 생성 기준인 61점에 미달했습니다.",
                 "sourceAttachmentNames":[],"templateSections":[],"draftSections":[],
                 "preparation":null,"preparationSchemaVersion":23}
                """, com.publicmonitor.backend.domain.analysis.web.dto.AnalysisResultRequest.Proposal.class);
        var stored = mapper.readTree(mapper.writeValueAsString(proposal));
        ((tools.jackson.databind.node.ObjectNode) stored).put("preparationSchemaVersion", schemaVersion);
        if (generationFailed) {
            ((tools.jackson.databind.node.ObjectNode) stored).put("draftReason", "확인 내용: 원문 검증 실패");
        }
        ReflectionTestUtils.setField(analysis, "proposalDirection", mapper.writeValueAsString(stored));
        ReflectionTestUtils.setField(analysis, "opportunityAssessment", "{\"scoringPolicyVersion\":1}");
        ReflectionTestUtils.setField(analysis, "comparisonSummary", mapper.writeValueAsString(java.util.Map.of(
                "legalReviewVersion", 2,
                "legalRisks", LegalReviewPolicy.TYPES.stream().map(type -> java.util.Map.of(
                        "type", type, "status", "NOT_FOUND", "summary", "관련 제한 없음"
                )).toList()
        )));
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection));
        given(analysisRepository.findByDocumentVersionId(200L)).willReturn(Optional.of(analysis));
        if (requiresAnalysis) {
            assertThat(service.prepare(10L).orElseThrow().documents().getFirst().analysisScope()).isEqualTo("FULL");
        } else {
            assertThat(service.prepare(10L)).isEmpty();
        }
    }

    @Test
    void 근거_스키마가_없는_기존_사업제안은_한번_다시_분석한다() {
        DocumentVersion version = version(1, 200L, "기존 사업공고", "게시글 본문");
        DocumentDetection detection = detection(version, 300L, DocumentChangeType.UNCHANGED_DOCUMENT);
        DocumentAnalysis analysis = mock(DocumentAnalysis.class);
        given(analysis.getOpportunityAssessment()).willReturn("{\"scoringPolicyVersion\":1}");
        given(analysis.requiresProposalSchemaUpgrade()).willReturn(true);
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection));
        given(analysisRepository.findByDocumentVersionId(200L)).willReturn(Optional.of(analysis));
        given(attachmentRepository.findAllByDocumentVersionId(200L)).willReturn(List.of());

        assertThat(service.prepare(10L).orElseThrow().documents()).hasSize(1);
    }

    @Test
    void 분석이_없는_변경없는_문서는_분석_대상에_포함한다() {
        DocumentVersion version = version(1, 200L, "기존 공고", "게시글 본문");
        DocumentDetection detection = detection(version, 300L, DocumentChangeType.UNCHANGED_DOCUMENT);
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection));
        given(analysisRepository.findByDocumentVersionId(200L)).willReturn(Optional.empty());
        given(attachmentRepository.findAllByDocumentVersionId(200L)).willReturn(List.of());

        assertThat(service.prepare(10L).orElseThrow().documents())
                .singleElement()
                .extracting(item -> item.changeType())
                .isEqualTo(DocumentChangeType.UNCHANGED_DOCUMENT);
    }

    @Test
    void 수정_문서는_직전_버전의_제목과_본문을_함께_전달한다() {
        DocumentVersion previous = version(1, 199L, "이전 제목", "이전 본문");
        DocumentVersion current = version(2, 200L, "수정 제목", "수정 본문");
        DocumentDetection detection = detection(current, 300L, DocumentChangeType.UPDATED_DOCUMENT);
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection));
        given(attachmentRepository.findAllByDocumentVersionId(200L)).willReturn(List.of());
        given(versionRepository.findByDocumentIdAndVersionNo(100L, 1)).willReturn(Optional.of(previous));

        var item = service.prepare(10L).orElseThrow().documents().getFirst();

        assertThat(item.previousVersion()).isNotNull();
        assertThat(item.previousVersion().versionId()).isEqualTo(199L);
        assertThat(item.previousVersion().title()).isEqualTo("이전 제목");
        assertThat(item.previousVersion().contentText()).isEqualTo("이전 본문");
        assertThat(item.previousVersion().attachments()).isEmpty();
    }

    @Test
    void 같은_이미지_재수집으로_본문을_복구하면_기존_미분석_공고를_분석한다() {
        var version = version(1, 200L, "결과 발표", null);
        var image = DocumentAttachment.create(version, "본문 이미지 1.jpg",
                "https://example.com/poster.jpg", "jpg", "image/jpeg", 500L,
                "a".repeat(64), null, AttachmentParseStatus.UNSUPPORTED, null);
        ReflectionTestUtils.setField(image, "id", 400L);
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection(version, 300L, DocumentChangeType.UNCHANGED_DOCUMENT)));
        given(attachmentRepository.findAllByDocumentVersionId(200L)).willReturn(List.of(image));
        assertThat(service.prepare(10L)).isEmpty();

        image.updateDownloadMetadata("image/jpeg", 500L, "a".repeat(64), "발표일은 12월 14일입니다.",
                AttachmentParseStatus.COMPLETED, null);
        var request = service.prepare(10L).orElseThrow().documents().getFirst();
        assertThat(request.attachments().getFirst().extractedText()).isEqualTo("발표일은 12월 14일입니다.");

        image.updateDownloadMetadata("image/jpeg", 500L, "a".repeat(64), null,
                AttachmentParseStatus.FAILED, "일시적 오류");
        assertThat(image.getExtractedText()).isEqualTo("발표일은 12월 14일입니다.");
        assertThat(image.getParseStatus()).isEqualTo(AttachmentParseStatus.COMPLETED);
        image.updateDownloadMetadata("image/jpeg", 500L, "b".repeat(64), null,
                AttachmentParseStatus.FAILED, "다른 이미지");
        assertThat(image.getExtractedText()).isNull();
    }

    @Test
    void 분석할_텍스트가_없는_문서는_요청에서_제외한다() {
        DocumentVersion version = version(1, 200L, "본문 없는 공고", null);
        DocumentDetection detection = detection(version, 300L, DocumentChangeType.NEW_DOCUMENT);
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection));
        given(attachmentRepository.findAllByDocumentVersionId(200L)).willReturn(List.of());

        assertThat(service.prepare(10L)).isEmpty();
    }

    @Test
    void 수정_문서는_이전_첨부와_현재_첨부를_버전별로_분리하여_전달한다() {
        DocumentVersion previous = version(1, 199L, "공고", "본문");
        DocumentVersion current = version(2, 200L, "공고", "본문");
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection(current, 300L, DocumentChangeType.UPDATED_DOCUMENT)));
        given(versionRepository.findByDocumentIdAndVersionNo(100L, 1)).willReturn(Optional.of(previous));
        given(attachmentRepository.findAllByDocumentVersionId(199L)).willReturn(List.of(
                attachment(previous, 390L, AttachmentParseStatus.COMPLETED, "접수 기한 9월 20일"),
                attachment(previous, 391L, AttachmentParseStatus.FAILED, "실패한 이전 추출 내용")
        ));
        given(attachmentRepository.findAllByDocumentVersionId(200L)).willReturn(List.of(
                attachment(current, 400L, AttachmentParseStatus.COMPLETED, "접수 기한 9월 30일")
        ));

        var item = service.prepare(10L).orElseThrow().documents().getFirst();

        assertThat(item.attachments()).singleElement().satisfies(file -> {
            assertThat(file.attachmentId()).isEqualTo(400L);
            assertThat(file.extractedText()).isEqualTo("접수 기한 9월 30일");
        });
        assertThat(item.previousVersion().attachments()).hasSize(2);
        assertThat(item.previousVersion().attachments().getFirst().attachmentId()).isEqualTo(390L);
        assertThat(item.previousVersion().attachments().getFirst().extractedText()).isEqualTo("접수 기한 9월 20일");
        assertThat(item.previousVersion().attachments().get(1).extractedText()).isNull();
        var json = new tools.jackson.databind.ObjectMapper().valueToTree(item.previousVersion());
        assertThat(json.get("attachments").get(0).get("extractedText").asString()).isEqualTo("접수 기한 9월 20일");
        assertThat(json.get("attachments").get(1).get("extractedText").isNull()).isTrue();
    }

    @Test
    void 이전_버전이_없으면_이전_첨부가_있다고_추정하지_않는다() {
        DocumentVersion current = version(2, 200L, "공고", "본문");
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection(current, 300L, DocumentChangeType.UPDATED_DOCUMENT)));
        assertThat(service.prepare(10L).orElseThrow().documents().getFirst().previousVersion()).isNull();
    }

    private DocumentVersion version(int versionNo, Long id, String title, String content) {
        DocumentVersion version = DocumentVersion.create(
                document, versionNo, title, content, "a".repeat(64), null, 0, LocalDateTime.now()
        );
        ReflectionTestUtils.setField(version, "id", id);
        return version;
    }

    @Test
    void reanalysisUsesOneFullJobWithoutChangingDocumentKindOrVersion() {
        var version = version(1, 200L, "기존 공고", "변경 없는 공고 본문입니다.");
        ReflectionTestUtils.setField(runSource.getMonitoringRun(), "reanalysisEnabled", true);
        var detection = detection(version, 300L, DocumentChangeType.UNCHANGED_DOCUMENT);
        given(detectionRepository.findAllByMonitoringRunSourceMonitoringRunIdOrderByIdAsc(10L))
                .willReturn(List.of(detection, detection));
        given(analysisRepository.findByDocumentVersionId(200L))
                .willReturn(Optional.of(mock(DocumentAnalysis.class)));

        assertThat(service.prepare(10L).orElseThrow().documents()).singleElement().satisfies(item -> {
            assertThat(item.changeType()).isEqualTo(DocumentChangeType.UNCHANGED_DOCUMENT);
            assertThat(item.analysisScope()).isEqualTo("FULL");
            assertThat(item.versionId()).isEqualTo(200L);
        });
        assertThat(detection.getAnalysisAction()).isEqualTo(com.publicmonitor.backend.domain.document.entity.AnalysisAction.REANALYZING);
    }

    private DocumentDetection detection(
            DocumentVersion version,
            Long id,
            DocumentChangeType changeType
    ) {
        DocumentDetection detection = DocumentDetection.create(
                runSource, document, version, changeType, LocalDateTime.now()
        );
        ReflectionTestUtils.setField(detection, "id", id);
        return detection;
    }

    private DocumentAttachment attachment(
            DocumentVersion version,
            Long id,
            AttachmentParseStatus status,
            String extractedText
    ) {
        DocumentAttachment attachment = DocumentAttachment.create(
                version,
                "첨부파일.hwpx",
                "https://example.com/file/" + id,
                "hwpx",
                "application/zip",
                100L,
                "b".repeat(64),
                extractedText,
                status,
                status == AttachmentParseStatus.FAILED ? "파싱 실패" : null
        );
        ReflectionTestUtils.setField(attachment, "id", id);
        return attachment;
    }
}
