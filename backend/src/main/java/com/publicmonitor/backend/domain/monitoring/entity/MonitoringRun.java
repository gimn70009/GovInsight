package com.publicmonitor.backend.domain.monitoring.entity;

import com.publicmonitor.backend.global.entity.BaseEntity;
import jakarta.persistence.CheckConstraint;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.SequenceGenerator;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import java.time.LocalDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Getter
@Entity
@Table(
        name = "monitoring_runs",
        uniqueConstraints = @UniqueConstraint(
                name = "uk_monitoring_runs_python_job_id",
                columnNames = "python_job_id"
        ),
        check = {
                @CheckConstraint(
                        name = "ck_monitoring_runs_status",
                        constraint = "status in ('REQUESTED', 'ACCEPTED', 'RUNNING', 'COLLECTED', 'COMPLETED', 'FAILED')"
                ),
                @CheckConstraint(
                        name = "ck_monitoring_runs_trigger_type",
                        constraint = "trigger_type in ('MANUAL', 'SCHEDULED')"
                ),
                @CheckConstraint(
                        name = "ck_monitoring_runs_counts",
                        constraint = "total_source_count >= 0 and success_source_count >= 0 "
                                + "and failed_source_count >= 0 and detected_document_count >= 0 "
                                + "and warning_count >= 0"
                ),
                @CheckConstraint(
                        name = "ck_monitoring_runs_source_counts",
                        constraint = "success_source_count + failed_source_count <= total_source_count"
                )
        }
)
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@SequenceGenerator(
        name = "monitoring_runs_sequence_generator",
        sequenceName = "monitoring_runs_sequence",
        allocationSize = 1
)
public class MonitoringRun extends BaseEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.SEQUENCE, generator = "monitoring_runs_sequence_generator")
    @Column(name = "run_id")
    private Long id;

    @Enumerated(EnumType.STRING)
    @Column(
            name = "status",
            nullable = false,
            length = 20,
            columnDefinition = "VARCHAR2(20) DEFAULT 'REQUESTED'"
    )
    private MonitoringRunStatus status = MonitoringRunStatus.REQUESTED;

    @Enumerated(EnumType.STRING)
    @Column(name = "trigger_type", nullable = false, length = 20)
    private MonitoringTriggerType triggerType;

    @Column(name = "reanalysis_enabled", nullable = false, columnDefinition = "NUMBER(1) DEFAULT 0")
    private boolean reanalysisEnabled;

    @Column(name = "python_job_id", length = 100)
    private String pythonJobId;

    @Column(name = "total_source_count", nullable = false, columnDefinition = "NUMBER DEFAULT 0")
    private int totalSourceCount;

    @Column(name = "success_source_count", nullable = false, columnDefinition = "NUMBER DEFAULT 0")
    private int successSourceCount;

    @Column(name = "failed_source_count", nullable = false, columnDefinition = "NUMBER DEFAULT 0")
    private int failedSourceCount;

    @Column(name = "detected_document_count", nullable = false, columnDefinition = "NUMBER DEFAULT 0")
    private int detectedDocumentCount;

    @Column(name = "warning_count", nullable = false, columnDefinition = "NUMBER DEFAULT 0")
    private int warningCount;

    @Column(name = "requested_at", nullable = false, columnDefinition = "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
    private LocalDateTime requestedAt;

    @Column(name = "accepted_at")
    private LocalDateTime acceptedAt;

    @Column(name = "started_at")
    private LocalDateTime startedAt;

    @Column(name = "completed_at")
    private LocalDateTime completedAt;

    @Column(name = "error_message", length = 2000)
    private String errorMessage;

    private MonitoringRun(MonitoringTriggerType triggerType, int totalSourceCount, LocalDateTime requestedAt) {
        this.triggerType = triggerType;
        this.totalSourceCount = totalSourceCount;
        this.requestedAt = requestedAt;
    }

    public static MonitoringRun create(
            MonitoringTriggerType triggerType,
            int totalSourceCount,
            LocalDateTime requestedAt
    ) {
        return new MonitoringRun(triggerType, totalSourceCount, requestedAt);
    }

    public static MonitoringRun create(MonitoringTriggerType triggerType, int totalSourceCount,
                                       LocalDateTime requestedAt, boolean reanalysisEnabled) {
        MonitoringRun run = create(triggerType, totalSourceCount, requestedAt);
        run.reanalysisEnabled = reanalysisEnabled;
        return run;
    }

    public void accept(String pythonJobId, LocalDateTime acceptedAt) {
        if (status != MonitoringRunStatus.REQUESTED) {
            throw new IllegalStateException("요청 상태인 실행만 접수할 수 있습니다.");
        }
        this.pythonJobId = pythonJobId;
        this.status = MonitoringRunStatus.ACCEPTED;
        this.acceptedAt = acceptedAt;
    }

    public void failAcceptance(String errorMessage, LocalDateTime failedAt) {
        if (status != MonitoringRunStatus.REQUESTED) {
            throw new IllegalStateException("요청 상태인 실행만 접수 실패로 변경할 수 있습니다.");
        }
        this.status = MonitoringRunStatus.FAILED;
        this.errorMessage = errorMessage;
        this.completedAt = failedAt;
    }

    public void start(LocalDateTime startedAt) {
        if (status == MonitoringRunStatus.ACCEPTED) {
            this.status = MonitoringRunStatus.RUNNING;
            this.startedAt = startedAt;
        }
    }

    public boolean isCollectionPending() {
        return status == MonitoringRunStatus.REQUESTED
                || status == MonitoringRunStatus.ACCEPTED
                || status == MonitoringRunStatus.RUNNING;
    }

    public boolean expireCollection(LocalDateTime cutoff, LocalDateTime now) {
        LocalDateTime collectionStartedAt = acceptedAt == null ? requestedAt : acceptedAt;
        if (!isCollectionPending() || collectionStartedAt.isAfter(cutoff)) {
            return false;
        }
        status = MonitoringRunStatus.FAILED;
        completedAt = now;
        errorMessage = "수집 결과 대기 시간이 초과됐습니다. 다시 실행해 주세요.";
        failedSourceCount = totalSourceCount;
        warningCount = totalSourceCount;
        return true;
    }

    public void completeCollection(
            int successSourceCount,
            int failedSourceCount,
            int detectedDocumentCount,
            int warningCount,
            LocalDateTime failedAt
    ) {
        this.successSourceCount = successSourceCount;
        this.failedSourceCount = failedSourceCount;
        this.detectedDocumentCount = detectedDocumentCount;
        this.warningCount = warningCount;
        if (successSourceCount == 0 && failedSourceCount > 0) {
            this.status = MonitoringRunStatus.FAILED;
            this.completedAt = failedAt;
            return;
        }
        this.status = MonitoringRunStatus.COLLECTED;
    }

    public void failAnalysis(String reason, LocalDateTime failedAt) {
        if (status != MonitoringRunStatus.COLLECTED)
            throw new IllegalStateException("수집 완료 상태인 실행만 분석 실패로 변경할 수 있습니다.");
        status = MonitoringRunStatus.FAILED;
        completedAt = failedAt;
        errorMessage = reason;
    }

    public void completeReport(LocalDateTime completedAt) {
        if (status != MonitoringRunStatus.COLLECTED) {
            throw new IllegalStateException("수집 완료 상태인 실행만 최종 완료할 수 있습니다.");
        }
        this.status = MonitoringRunStatus.COMPLETED;
        this.completedAt = completedAt;
        this.errorMessage = null;
    }
}
