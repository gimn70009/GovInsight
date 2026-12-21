-- Oracle, existing schemas with Hibernate DDL disabled. Apply once before startup.
CREATE TABLE analysis_settings (
    settings_id NUMBER(19) PRIMARY KEY,
    version NUMBER(19) NOT NULL,
    reanalysis_enabled NUMBER(1) NOT NULL
);
ALTER TABLE monitoring_runs ADD (reanalysis_enabled NUMBER(1) DEFAULT 0 NOT NULL);
ALTER TABLE document_detections ADD (analysis_action VARCHAR2(24));
