package com.publicmonitor.backend.domain.document.entity;

/** What happened to the analysis in this detection, independent of document changes. */
public enum AnalysisAction {
    CHECKING, ANALYZED, REANALYZING, REANALYZED, REUSED, REANALYSIS_FAILED
}
