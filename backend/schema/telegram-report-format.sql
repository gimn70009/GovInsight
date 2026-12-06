-- Additive migration for existing Oracle databases using ddl-auto=none/validate.
-- Zero preserves the original split boundaries for partially sent legacy deliveries.
ALTER TABLE telegram_deliveries ADD (format_version NUMBER(10) DEFAULT 0 NOT NULL);
