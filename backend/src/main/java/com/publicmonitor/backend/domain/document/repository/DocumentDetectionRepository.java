package com.publicmonitor.backend.domain.document.repository;

import com.publicmonitor.backend.domain.analysis.entity.OpportunityPriority;
import com.publicmonitor.backend.domain.document.entity.DocumentDetection;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionSummaryRow;
import com.publicmonitor.backend.domain.document.web.dto.DocumentPriorityCounts;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface DocumentDetectionRepository extends JpaRepository<DocumentDetection, Long> {

    String SUMMARY_QUERY = """
            select new com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionSummaryRow(
                runSource.monitoringRun.id, detection.id, document.id, version.id,
                source.organizationName, source.boardName, version.title,
                detection.changeType, version.attachmentCount, analysis.importance,
                analysis.opportunityScore, analysis.opportunityPriority, detection.detectedAt,
                latestDetection.monitoringRunSource.monitoringRun.status, analysisTask.state,
                detection.analysisAction, latestDetection.monitoringRunSource.monitoringRun.id
            )
            from DocumentDetection detection
            join detection.document document
            join detection.documentVersion version
            join detection.monitoringRunSource runSource
            join runSource.monitoringSource source
            left join DocumentAnalysis analysis on analysis.documentVersion = version
            join DocumentDetection latestDetection on latestDetection.documentVersion = version
                and not exists (select newer.id from DocumentDetection newer
                    where newer.documentVersion = version
                      and (newer.detectedAt > latestDetection.detectedAt
                        or (newer.detectedAt = latestDetection.detectedAt and newer.id > latestDetection.id)))
            left join AnalysisTask analysisTask on analysisTask.run = latestDetection.monitoringRunSource.monitoringRun
            where (:runId is null or runSource.monitoringRun.id = :runId)
              and (:fromDateTime is null or detection.detectedAt >= :fromDateTime)
              and (:toDateTime is null or detection.detectedAt <= :toDateTime)
            """;

    String COUNT_FROM = """
            from DocumentDetection detection
            join detection.documentVersion version
            join detection.monitoringRunSource runSource
            join runSource.monitoringSource source
            left join DocumentAnalysis analysis on analysis.documentVersion = version
            where (:runId is null or runSource.monitoringRun.id = :runId)
              and (:fromDateTime is null or detection.detectedAt >= :fromDateTime)
              and (:toDateTime is null or detection.detectedAt <= :toDateTime)
            """;

    String SUMMARY_COUNT_QUERY = "select count(detection) " + COUNT_FROM;
    String PRIORITY_COUNTS = """
            select new com.publicmonitor.backend.domain.document.web.dto.DocumentPriorityCounts(
                count(detection),
                count(case when analysis.opportunityPriority = HIGH then 1 end),
                count(case when analysis.opportunityPriority = NORMAL then 1 end),
                count(case when analysis.opportunityPriority = LOW then 1 end))
            """ + COUNT_FROM;

    boolean existsByMonitoringRunSourceIdAndDocumentId(Long runSourceId, Long documentId);

    Optional<DocumentDetection> findTopByDocumentVersionIdOrderByDetectedAtDescIdDesc(Long versionId);

    @Query(value = SUMMARY_QUERY + " order by detection.detectedAt desc, detection.id desc", countQuery = SUMMARY_COUNT_QUERY)
    Page<DocumentDetectionSummaryRow> findSummaries(
            @Param("runId") Long runId,
            @Param("fromDateTime") LocalDateTime fromDateTime,
            @Param("toDateTime") LocalDateTime toDateTime,
            Pageable pageable
    );

    @Query(
            value = SUMMARY_QUERY + """
                    order by
                        case when analysis.opportunityScore is null then 1 else 0 end,
                        analysis.opportunityScore desc,
                        detection.detectedAt desc,
                        detection.id desc
                    """,
            countQuery = SUMMARY_COUNT_QUERY
    )
    Page<DocumentDetectionSummaryRow> findSummariesOrderByOpportunityScore(
            @Param("runId") Long runId,
            @Param("fromDateTime") LocalDateTime fromDateTime,
            @Param("toDateTime") LocalDateTime toDateTime,
            Pageable pageable
    );

    String BOOKMARK_FILTER = """
              and exists (select b.id from DocumentBookmark b
                          where b.user.id = :userId and b.version.id = detection.documentVersion.id)
              and not exists (select newer.id from DocumentDetection newer
                              where newer.documentVersion.id = detection.documentVersion.id
                                and (newer.detectedAt > detection.detectedAt
                                     or (newer.detectedAt = detection.detectedAt and newer.id > detection.id)))
            """;

    @Query(value = SUMMARY_QUERY + BOOKMARK_FILTER + """
            order by case when :byScore = true then coalesce(analysis.opportunityScore, -1) else 0 end desc,
                     detection.detectedAt desc, detection.id desc
            """, countQuery = SUMMARY_COUNT_QUERY + BOOKMARK_FILTER)
    Page<DocumentDetectionSummaryRow> findBookmarkedSummaries(
            @Param("userId") Long userId, @Param("runId") Long runId,
            @Param("fromDateTime") LocalDateTime fromDateTime,
            @Param("toDateTime") LocalDateTime toDateTime,
            @Param("byScore") boolean byScore, Pageable pageable);

    String SEARCH_FILTER = """
              and (:searchPattern is null or
                   lower(concat(source.organizationName, ' ', source.boardName, ' ', version.title))
                       like :searchPattern escape '!')
            """;
    String PRIORITY_FILTER = """
              and (:priority is null or analysis.opportunityPriority = :priority)
            """;
    String SEARCH_ORDER = """
            order by case when :byScore = true then coalesce(analysis.opportunityScore, -1) else 0 end desc,
                     detection.detectedAt desc, detection.id desc
            """;

    @Query(PRIORITY_COUNTS + SEARCH_FILTER)
    DocumentPriorityCounts countPriorities(
            @Param("runId") Long runId, @Param("fromDateTime") LocalDateTime fromDateTime,
            @Param("toDateTime") LocalDateTime toDateTime, @Param("searchPattern") String searchPattern);

    @Query(PRIORITY_COUNTS + BOOKMARK_FILTER + SEARCH_FILTER)
    DocumentPriorityCounts countBookmarkedPriorities(
            @Param("userId") Long userId, @Param("runId") Long runId,
            @Param("fromDateTime") LocalDateTime fromDateTime, @Param("toDateTime") LocalDateTime toDateTime,
            @Param("searchPattern") String searchPattern);

    @Query(SUMMARY_QUERY + SEARCH_FILTER + PRIORITY_FILTER + SEARCH_ORDER)
    List<DocumentDetectionSummaryRow> findFilteredSummaries(
            @Param("runId") Long runId,
            @Param("fromDateTime") LocalDateTime fromDateTime,
            @Param("toDateTime") LocalDateTime toDateTime,
            @Param("searchPattern") String searchPattern,
            @Param("priority") OpportunityPriority priority,
            @Param("byScore") boolean byScore, Pageable pageable);

    @Query(SUMMARY_QUERY + BOOKMARK_FILTER + SEARCH_FILTER + PRIORITY_FILTER + SEARCH_ORDER)
    List<DocumentDetectionSummaryRow> findFilteredBookmarkedSummaries(
            @Param("userId") Long userId, @Param("runId") Long runId,
            @Param("fromDateTime") LocalDateTime fromDateTime,
            @Param("toDateTime") LocalDateTime toDateTime,
            @Param("searchPattern") String searchPattern,
            @Param("priority") OpportunityPriority priority,
            @Param("byScore") boolean byScore, Pageable pageable);
}
