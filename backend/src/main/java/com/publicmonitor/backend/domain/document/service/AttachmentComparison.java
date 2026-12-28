package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.CollectionResultRequest.CollectedAttachment;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;

/** Missing bytes are not evidence of a replacement. Match only unambiguous file identities. */
final class AttachmentComparison {
    private record Key(String name, String url) {}

    private final Map<Key, DocumentAttachment> saved = new HashMap<>();
    private final Map<Key, CollectedAttachment> incoming = new HashMap<>();

    AttachmentComparison(List<DocumentAttachment> previous, List<CollectedAttachment> collected) {
        for (var item : previous) {
            var key = new Key(item.getFileName(), item.getDownloadUrl());
            saved.put(key, saved.containsKey(key) ? null : item);
        }
        for (var item : collected) {
            var key = new Key(item.fileName(), item.downloadUrl());
            incoming.put(key, incoming.containsKey(key) ? null : item);
        }
    }

    boolean matches(String previousHash, String title, String content, List<CollectedAttachment> collected,
                    DocumentVersionHasher hasher, Function<DocumentAttachment, String> lastKnownHash) {
        var comparable = collected.stream().map(item -> {
            var key = new Key(item.fileName(), item.downloadUrl());
            var old = saved.get(key);
            if (old == null || incoming.get(key) == null) return item;
            if (item.fileHash() == null && item.parseStatus() == AttachmentParseStatus.FAILED) {
                return signature(item, old.getFileHash());
            }
            if (old.getFileHash() == null && old.getParseStatus() == AttachmentParseStatus.FAILED
                    && item.fileHash() != null) {
                String known = lastKnownHash.apply(old);
                if (known == null || known.equals(item.fileHash())) return signature(item, null);
            }
            return item;
        }).toList();
        return previousHash.equals(hasher.hash(title, content, comparable));
    }

    private static CollectedAttachment signature(CollectedAttachment item, String hash) {
        return new CollectedAttachment(item.fileName(), item.downloadUrl(), null, null, hash,
                item.parseStatus(), null);
    }

    boolean updateMetadata() {
        boolean recovered = false;
        for (var entry : saved.entrySet()) {
            var old = entry.getValue();
            var item = incoming.get(entry.getKey());
            if (old == null || item == null) continue;
            if (item.parseStatus() == AttachmentParseStatus.FAILED
                    && (item.fileHash() == null || old.getParseStatus() == AttachmentParseStatus.COMPLETED)) {
                continue;
            }
            recovered |= old.getParseStatus() == AttachmentParseStatus.FAILED
                    && item.parseStatus() == AttachmentParseStatus.COMPLETED
                    && item.extractedText() != null && !item.extractedText().isBlank();
            var archive = ZipArchiveContent.reconcile(old.getExtractedText(), item.extractedText(), item.archiveEntriesJson());
            old.updateDownloadMetadata(item.contentType(), item.fileSize(), item.fileHash(),
                    archive.text(), item.parseStatus(), item.errorMessage());
            old.recordArchiveEntries(archive.entriesJson());
            old.recordPageTexts(item.pageTextsJson());
        }
        return recovered;
    }
}
