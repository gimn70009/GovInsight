package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.analysis.entity.AnalysisTask;
import com.publicmonitor.backend.domain.document.entity.AnalysisAction;
import com.publicmonitor.backend.domain.document.entity.DocumentAnalysisStatus;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringRunStatus;

final class DocumentAnalysisStatusResolver {
    private DocumentAnalysisStatusResolver() {}

    // The saved analysis belongs to the version, but each detection keeps its own action.
    static AnalysisAction action(AnalysisAction recorded, boolean hasAnalysis, Long runId, Long latestRunId,
                                 MonitoringRunStatus status, AnalysisTask.State task) {
        boolean active = isProcessing(status, task) && task != AnalysisTask.State.ANALYZED
                && java.util.Objects.equals(runId, latestRunId);
        if (recorded == AnalysisAction.REANALYZING && !active) return AnalysisAction.REANALYSIS_FAILED;
        if (recorded == null && hasAnalysis && active) return AnalysisAction.CHECKING;
        return recorded;
    }

    static boolean isProcessing(MonitoringRunStatus runStatus, AnalysisTask.State taskState) {
        return runStatus != null && MonitoringRunStatus.inProgress().contains(runStatus)
                && taskState != AnalysisTask.State.DONE && taskState != AnalysisTask.State.FAILED;
    }

    static DocumentAnalysisStatus resolve(boolean hasAnalysis, MonitoringRunStatus runStatus,
                                          AnalysisTask.State taskState) {
        if (hasAnalysis) return DocumentAnalysisStatus.COMPLETED;
        // ANALYZED means all analysis callbacks have been stored; only proposals remain.
        return isProcessing(runStatus, taskState) && taskState != AnalysisTask.State.ANALYZED
                ? DocumentAnalysisStatus.PENDING : DocumentAnalysisStatus.FAILED;
    }
}
