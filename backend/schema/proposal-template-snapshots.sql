-- Existing Oracle databases. One immutable source key, shared across users.
CREATE TABLE proposal_template_snapshots (
    input_hash VARCHAR2(64) NOT NULL,
    outline_json CLOB NOT NULL,
    CONSTRAINT pk_proposal_template_snapshots PRIMARY KEY (input_hash)
);
