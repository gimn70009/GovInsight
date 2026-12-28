package com.publicmonitor.backend.domain.document.web.dto;

import com.publicmonitor.backend.domain.analysis.entity.DocumentImportance;
import com.publicmonitor.backend.domain.analysis.entity.OpportunityPriority;
import com.publicmonitor.backend.domain.document.entity.DocumentChangeType;
import io.swagger.v3.oas.annotations.media.Schema;
import java.time.LocalDateTime;

@Schema(description = "감지 문서 목록 항목")
public record DocumentDetectionSummaryResponse(
        @Schema(description = "모니터링 실행 식별자", example = "3") Long runId,
        @Schema(description = "감지 식별자", example = "15") Long detectionId,
        @Schema(description = "문서 식별자", example = "8") Long documentId,
        @Schema(description = "문서 버전 식별자", example = "10") Long versionId,
        @Schema(description = "기관명", example = "기후에너지환경부") String organizationName,
        @Schema(description = "게시판명", example = "공지/공고") String boardName,
        @Schema(description = "문서 제목") String title,
        @Schema(description = "변경 유형", example = "NEW_DOCUMENT") DocumentChangeType changeType,
        @Schema(description = "첨부파일 수", example = "2") int attachmentCount,
        @Schema(description = "문서 자체 중요도", example = "HIGH", nullable = true) DocumentImportance importance,
        @Schema(description = "회사 기회 종합 점수", example = "64", nullable = true) Integer opportunityScore,
        @Schema(description = "회사 대응 우선순위", example = "NORMAL", nullable = true)
        OpportunityPriority opportunityPriority,
        @Schema(description = "마지막 확인 시각") LocalDateTime lastCheckedAt,
        @Schema(description = "분석 상태. 같은 버전의 저장 결과와 최신 실행 기준: PENDING/COMPLETED/FAILED")
        com.publicmonitor.backend.domain.document.entity.DocumentAnalysisStatus analysisStatus,
        @Schema(description = "이번 감지에서 수행한 분석 작업. 과거 기록은 null")
        com.publicmonitor.backend.domain.document.entity.AnalysisAction analysisAction
) {
    public DocumentDetectionSummaryResponse(
            Long detectionId,
            Long documentId,
            Long versionId,
            String organizationName,
            String boardName,
            String title,
            DocumentChangeType changeType,
            int attachmentCount,
            DocumentImportance importance,
            LocalDateTime lastCheckedAt
    ) {
        this(
                null, detectionId, documentId, versionId, organizationName, boardName, title,
                changeType, attachmentCount, importance, null, null, lastCheckedAt,
                importance == null ? com.publicmonitor.backend.domain.document.entity.DocumentAnalysisStatus.PENDING
                        : com.publicmonitor.backend.domain.document.entity.DocumentAnalysisStatus.COMPLETED, null
        );
    }
}
