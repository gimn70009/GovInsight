-- Existing Oracle installations using ddl-auto=none/validate.
ALTER TABLE document_attachments ADD (page_texts_json CLOB);
