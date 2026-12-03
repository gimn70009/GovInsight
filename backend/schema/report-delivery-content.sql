-- Additive migration for existing Oracle databases using ddl-auto=none/validate.
ALTER TABLE monitoring_reports ADD (delivery_text CLOB, delivery_html CLOB);
ALTER TABLE telegram_deliveries ADD (sent_part_count NUMBER(10) DEFAULT 0 NOT NULL);
