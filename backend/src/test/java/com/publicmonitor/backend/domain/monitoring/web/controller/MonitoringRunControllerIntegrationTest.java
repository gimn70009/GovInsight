package com.publicmonitor.backend.domain.monitoring.web.controller;

import com.publicmonitor.backend.domain.analysis.service.AnalysisJobRequestService;
import com.publicmonitor.backend.domain.analysis.service.AnalysisResultService;
import com.publicmonitor.backend.domain.analysis.entity.DocumentImportance;
import com.publicmonitor.backend.domain.document.entity.DocumentChangeType;
import com.publicmonitor.backend.domain.document.service.DocumentDetectionQueryService;
import com.publicmonitor.backend.domain.document.service.DocumentDetectionSort;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionSummaryResponse;
import com.publicmonitor.backend.domain.document.web.dto.DocumentPageResponse;
import com.publicmonitor.backend.domain.document.web.dto.DocumentPriorityCounts;
import com.publicmonitor.backend.domain.document.service.CollectionResultService;
import static org.mockito.BDDMockito.given;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRunStatus;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringTriggerType;
import com.publicmonitor.backend.domain.monitoring.exception.MonitoringJobAcceptanceException;
import com.publicmonitor.backend.domain.monitoring.exception.NoActiveMonitoringSourceException;
import com.publicmonitor.backend.domain.monitoring.service.MonitoringRunService;
import com.publicmonitor.backend.domain.monitoring.service.MonitoringSourceService;
import com.publicmonitor.backend.domain.monitoring.web.dto.CreateMonitoringRunResponse;
import com.publicmonitor.backend.domain.monitoring.web.dto.MonitoringRunSummaryResponse;
import com.publicmonitor.backend.domain.user.repository.UserRepository;
import com.publicmonitor.backend.global.response.PageResponse;
import java.time.LocalDateTime;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.security.test.context.support.WithMockUser;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

@MockitoBean(types = {
        com.publicmonitor.backend.domain.settings.repository.AnalysisSettingsRepository.class,
        com.publicmonitor.backend.domain.settings.repository.EvaluationSettingsRepository.class,
        com.publicmonitor.backend.domain.settings.repository.EvaluationSettingsRevisionRepository.class,
        com.publicmonitor.backend.domain.analysis.repository.DocumentAnalysisRepository.class,
        com.publicmonitor.backend.domain.analysis.service.OpportunityRankingInitializer.class,
        com.publicmonitor.backend.domain.analysis.service.AnalysisTaskService.class,
        com.publicmonitor.backend.domain.analysis.service.AnalysisRecoveryScheduler.class,
        com.publicmonitor.backend.domain.monitoring.service.MonitoringCollectionRecovery.class,
        com.publicmonitor.backend.domain.monitoring.service.MonitoringCollectionRecoveryService.class
})
@SpringBootTest(properties = {
    "app.report.recovery.enabled=false",
    "app.telegram.commands.enabled=false",
        "spring.autoconfigure.exclude="
                + "org.springframework.boot.jdbc.autoconfigure.DataSourceAutoConfiguration,"
                + "org.springframework.boot.hibernate.autoconfigure.HibernateJpaAutoConfiguration",
        "app.jwt.secret=VGhpcy1pcy1hLXRlc3Qtc2VjcmV0LWtleS10aGF0LWlzLWxvbmc=",
        "app.jwt.access-token-expiration=1h",
        "app.local-admin.enabled=false",
        "app.jpa-auditing.enabled=false",
        "app.monitoring.schedule.enabled=false"
})
@AutoConfigureMockMvc
@WithMockUser(roles = "ADMIN")
class MonitoringRunControllerIntegrationTest {

    @MockitoBean
    private CollectionResultService collectionResultService;

    @MockitoBean
    private AnalysisJobRequestService analysisJobRequestService;

    @MockitoBean
    private AnalysisResultService analysisResultService;
    @MockitoBean
    private DocumentDetectionQueryService documentDetectionQueryService;


    @MockitoBean
    private com.publicmonitor.backend.domain.monitoring.service.MonitoringRunWarningService warningService;

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private MonitoringRunService monitoringRunService;

    @MockitoBean
    private MonitoringSourceService monitoringSourceService;

    @MockitoBean
    private UserRepository userRepository;

    @Test
    void 실행_경고_상세를_조회한다() throws Exception {
        given(warningService.find(12L)).willReturn(
                new com.publicmonitor.backend.domain.monitoring.web.dto.MonitoringRunWarningsResponse(12L, 1,
                        List.of(new com.publicmonitor.backend.domain.monitoring.web.dto.MonitoringRunWarningsResponse.Warning(
                                "ATTACHMENT_READ", "기관", "공고", "지원사업", "신청서.hwpx", "응답 대기 시간이 초과됐어요.", 1))));
        mockMvc.perform(get("/api/monitoring-runs/12/warnings"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.runId").value(12))
                .andExpect(jsonPath("$.data.warningCount").value(1))
                .andExpect(jsonPath("$.data.warnings[0].fileName").value("신청서.hwpx"));
    }

    @Test
    void 잘못된_경고_실행번호는_400이고_없는_실행은_404다() throws Exception {
        mockMvc.perform(get("/api/monitoring-runs/0/warnings")).andExpect(status().isBadRequest());
        given(warningService.find(99L)).willThrow(new com.publicmonitor.backend.domain.monitoring.exception.MonitoringRunNotFoundException());
        mockMvc.perform(get("/api/monitoring-runs/99/warnings"))
                .andExpect(status().isNotFound()).andExpect(jsonPath("$.code").value("MONITORING_RUN_404_1"));
    }

    @Test
    @org.springframework.security.test.context.support.WithAnonymousUser
    void 로그인하지_않으면_경고_상세를_조회할_수_없다() throws Exception {
        mockMvc.perform(get("/api/monitoring-runs/12/warnings")).andExpect(status().isUnauthorized());
        org.mockito.Mockito.verifyNoInteractions(warningService);
    }

    @Test
    void 수동_모니터링_실행을_생성하면_201을_반환한다() throws Exception {
        LocalDateTime requestedAt = LocalDateTime.of(2026, 8, 12, 10, 0);
        given(monitoringRunService.create(MonitoringTriggerType.MANUAL))
                .willReturn(new CreateMonitoringRunResponse(
                        1L,
                        MonitoringRunStatus.ACCEPTED,
                        MonitoringTriggerType.MANUAL,
                        2,
                        requestedAt
                ));

        mockMvc.perform(post("/api/monitoring-runs"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.isSuccess").value(true))
                .andExpect(jsonPath("$.success").doesNotExist())
                .andExpect(jsonPath("$.code").value("SUCCESS_201"))
                .andExpect(jsonPath("$.data.runId").value(1))
                .andExpect(jsonPath("$.data.status").value("ACCEPTED"))
                .andExpect(jsonPath("$.data.triggerType").value("MANUAL"))
                .andExpect(jsonPath("$.data.totalSourceCount").value(2))
                .andExpect(jsonPath("$.data.requestedAt").value("2026-08-12T10:00:00"));
    }

    @Test
    void 활성_소스가_없으면_실행_생성은_422를_반환한다() throws Exception {
        given(monitoringRunService.create(MonitoringTriggerType.MANUAL))
                .willThrow(new NoActiveMonitoringSourceException());

        mockMvc.perform(post("/api/monitoring-runs"))
                .andExpect(status().isUnprocessableContent())
                .andExpect(jsonPath("$.isSuccess").value(false))
                .andExpect(jsonPath("$.success").doesNotExist())
                .andExpect(jsonPath("$.code").value("MONITORING_RUN_422_1"))
                .andExpect(jsonPath("$.message").value("실행할 활성 모니터링 소스가 없습니다."));
    }

    @Test
    void Python_작업_접수에_실패하면_502를_반환한다() throws Exception {
        given(monitoringRunService.create(MonitoringTriggerType.MANUAL))
                .willThrow(new MonitoringJobAcceptanceException());

        mockMvc.perform(post("/api/monitoring-runs"))
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.code").value("MONITORING_RUN_502_1"))
                .andExpect(jsonPath("$.message").value("Python 모니터링 작업 접수에 실패했습니다."));
    }

    @Test
    void 실행_이력_목록을_조회한다() throws Exception {
        LocalDateTime requestedAt = LocalDateTime.of(2026, 8, 12, 10, 0);
        given(monitoringRunService.findAll(0, 20)).willReturn(new PageResponse<>(
                List.of(new MonitoringRunSummaryResponse(1L, requestedAt, MonitoringTriggerType.MANUAL,
                        MonitoringRunStatus.COMPLETED, 2, 5, 1, "주요 공고 요약")),
                0, 20, 1, 1, true, true
        ));

        mockMvc.perform(get("/api/monitoring-runs"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content.length()").value(1))
                .andExpect(jsonPath("$.data.content[0].runId").value(1))
                .andExpect(jsonPath("$.data.content[0].requestedAt").value("2026-08-12T10:00:00"))
                .andExpect(jsonPath("$.data.content[0].triggerType").value("MANUAL"))
                .andExpect(jsonPath("$.data.content[0].status").value("COMPLETED"))
                .andExpect(jsonPath("$.data.content[0].detectedDocumentCount").value(5))
                .andExpect(jsonPath("$.data.content[0].warningCount").value(1))
                .andExpect(jsonPath("$.data.content[0].reportTitle").value("주요 공고 요약"))
                .andExpect(jsonPath("$.data.totalElements").value(1))
                .andExpect(jsonPath("$.data.page").value(0))
                .andExpect(jsonPath("$.data.last").value(true));
    }

    @Test
    void 감지_문서_목록을_조회한다() throws Exception {
        LocalDateTime checkedAt = LocalDateTime.of(2026, 8, 21, 13, 31, 55);
        given(documentDetectionQueryService.findAll(0, 20, null, null, null, DocumentDetectionSort.LATEST, null, null)).willReturn(new DocumentPageResponse(
                List.of(new DocumentDetectionSummaryResponse(
                        15L, 8L, 10L, "기후에너지환경부", "공지/공고", "기업 지원사업 모집 공고",
                        DocumentChangeType.NEW_DOCUMENT, 2, DocumentImportance.HIGH, checkedAt
                )),
                0, 20, 1, 1, true, true, new DocumentPriorityCounts(1, 0, 0, 0)
        ));

        mockMvc.perform(get("/api/document-detections"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content.length()").value(1))
                .andExpect(jsonPath("$.data.priorityCounts.all").value(1))
                .andExpect(jsonPath("$.data.content[0].detectionId").value(15))
                .andExpect(jsonPath("$.data.content[0].organizationName").value("기후에너지환경부"))
                .andExpect(jsonPath("$.data.content[0].boardName").value("공지/공고"))
                .andExpect(jsonPath("$.data.content[0].changeType").value("NEW_DOCUMENT"))
                .andExpect(jsonPath("$.data.content[0].attachmentCount").value(2))
                .andExpect(jsonPath("$.data.content[0].importance").value("HIGH"))
                .andExpect(jsonPath("$.data.content[0].lastCheckedAt").value("2026-08-21T13:31:55"))
                .andExpect(jsonPath("$.data.totalElements").value(1));
    }

    @Test
    void 목록_페이징_범위가_올바르지_않으면_400을_반환한다() throws Exception {
        mockMvc.perform(get("/api/monitoring-runs?page=-1"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/document-detections?size=101"))
                .andExpect(status().isBadRequest());
    }
    @MockitoBean
    private com.publicmonitor.backend.domain.document.service.DocumentBookmarkService bookmarkService;

    @Test
    void 검색어와_우선순위를_조회서비스에_전달한다() throws Exception {
        given(documentDetectionQueryService.findAll(0, 20, null, null, 7L, DocumentDetectionSort.OPPORTUNITY_SCORE,
                "스마트워치", com.publicmonitor.backend.domain.analysis.entity.OpportunityPriority.HIGH))
                .willReturn(new DocumentPageResponse(List.of(), 0, 20, 0, 0, true, true, new DocumentPriorityCounts(0, 0, 0, 0)));
        mockMvc.perform(get("/api/document-detections").param("query", "스마트워치").param("priority", "HIGH")
                        .param("runId", "7").param("sort", "OPPORTUNITY_SCORE"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.totalElements").value(0));
        org.mockito.Mockito.verify(documentDetectionQueryService).findAll(0, 20, null, null, 7L,
                DocumentDetectionSort.OPPORTUNITY_SCORE, "스마트워치", com.publicmonitor.backend.domain.analysis.entity.OpportunityPriority.HIGH);
    }

    @Test
    void 북마크_검색은_로그인_계정과_검색조건을_함께_전달한다() throws Exception {
        var account = com.publicmonitor.backend.domain.user.entity.User.create("search-test", "test", com.publicmonitor.backend.domain.user.entity.Role.ADMIN);
        org.springframework.test.util.ReflectionTestUtils.setField(account, "id", 4L);
        given(bookmarkService.findAll(4L, 0, 20, null, null, DocumentDetectionSort.LATEST,
                "AI", com.publicmonitor.backend.domain.analysis.entity.OpportunityPriority.NORMAL))
                .willReturn(new DocumentPageResponse(List.of(), 0, 20, 0, 0, true, true, new DocumentPriorityCounts(0, 0, 0, 0)));
        mockMvc.perform(get("/api/bookmarks/documents").param("query", "AI").param("priority", "NORMAL")
                        .with(org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user(
                                new com.publicmonitor.backend.global.security.CustomUserDetails(account))))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.totalElements").value(0));
        org.mockito.Mockito.verify(bookmarkService).findAll(4L, 0, 20, null, null, DocumentDetectionSort.LATEST,
                "AI", com.publicmonitor.backend.domain.analysis.entity.OpportunityPriority.NORMAL);
    }

    @Test
    void 잘못된_우선순위와_과도한_검색어를_거부한다() throws Exception {
        for (String path : List.of("/api/document-detections", "/api/bookmarks/documents")) {
            mockMvc.perform(get(path).param("priority", "INVALID")).andExpect(status().isBadRequest());
            mockMvc.perform(get(path).param("query", "a".repeat(501))).andExpect(status().isBadRequest());
        }
    }

    @Test
    void 진행중인_실행이_있으면_수동요청에_409를_반환한다() throws Exception {
        given(monitoringRunService.create(MonitoringTriggerType.MANUAL))
                .willThrow(new com.publicmonitor.backend.domain.monitoring.exception.MonitoringAlreadyRunningException());
        mockMvc.perform(post("/api/monitoring-runs"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value("MONITORING_RUN_409_1"))
                .andExpect(jsonPath("$.message").value("이미 모니터링이 진행 중입니다. 완료 후 다시 실행해 주세요."));
    }

    @Test
    void 페이지와_무관한_진행상태를_조회한다() throws Exception {
        given(monitoringRunService.activity()).willReturn(
                new com.publicmonitor.backend.domain.monitoring.web.dto.MonitoringRunActivityResponse(true, 5L, MonitoringRunStatus.COLLECTED));
        mockMvc.perform(get("/api/monitoring-runs/active")).andExpect(status().isOk())
                .andExpect(jsonPath("$.data.running").value(true))
                .andExpect(jsonPath("$.data.runId").value(5))
                .andExpect(jsonPath("$.data.status").value("COLLECTED"));
    }

    @Test
    @org.springframework.security.test.context.support.WithAnonymousUser
    void 진행상태_조회도_인증이_필요하다() throws Exception {
        mockMvc.perform(get("/api/monitoring-runs/active")).andExpect(status().isUnauthorized());
    }

}
