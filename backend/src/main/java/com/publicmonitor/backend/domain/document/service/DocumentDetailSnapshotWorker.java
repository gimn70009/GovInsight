package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.repository.DocumentDetailSnapshotRepository;
import jakarta.annotation.PreDestroy;
import java.time.*;
import java.util.concurrent.*;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.data.domain.PageRequest;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Slf4j @Component
@ConditionalOnProperty(name = "app.document-detail.worker.enabled", matchIfMissing = true)
public class DocumentDetailSnapshotWorker {
    private final DocumentDetailSnapshotRepository snapshots;
    private final DocumentDetailSnapshotStore store;
    private final DocumentDetailSnapshotBuilder builder;
    private final DocumentDetailBackfill backfill;
    private long before = Long.MAX_VALUE;
    private final Clock clock;
    private final java.util.Set<Long> running = ConcurrentHashMap.newKeySet();
    private final ExecutorService executor = Executors.newFixedThreadPool(2,
            Thread.ofPlatform().name("document-detail-", 0).daemon().factory());
    public DocumentDetailSnapshotWorker(DocumentDetailSnapshotRepository snapshots, DocumentDetailSnapshotStore store,
                                        DocumentDetailSnapshotBuilder builder, DocumentDetailBackfill backfill, Clock clock) {
        this.snapshots = snapshots; this.store = store; this.builder = builder; this.backfill = backfill; this.clock = clock;
    }
    @Scheduled(fixedDelayString = "${app.document-detail.worker.interval-ms:3000}",
            initialDelayString = "${app.document-detail.worker.initial-delay-ms:5000}")
    public synchronized void refresh() {
        for (var id : snapshots.findMissing(PageRequest.of(0, 20))) {
            try { store.enqueueMissing(id); }
            catch (RuntimeException e) { log.warn("Detail snapshot enqueue failed. version_id={} type={}", id, e.getClass().getSimpleName()); }
        }
        int capacity = 2 - running.size();
        if (capacity <= 0) return;
        var now = LocalDateTime.now(clock.withZone(ZoneId.of("Asia/Seoul")));
        var due = snapshots.findDue(now, DocumentDetailSnapshotStore.POLICY, PageRequest.of(0, capacity));
        for (var id : due) {
            if (!running.add(id)) continue;
            try { executor.execute(() -> build(id)); }
            catch (RejectedExecutionException stopped) { running.remove(id); }
        }
        // Once per startup, use idle slots for stored citations and unresolved business types without invalidating paid analyses.
        int idle = capacity - due.size();
        if (idle <= 0 || before == 0) return;
        var candidates = snapshots.findSupplementCandidates(before, PageRequest.of(0, idle));
        for (var id : candidates) {
            before = id;
            if (!running.add(id)) continue;
            try { executor.execute(() -> supplement(id)); }
            catch (RejectedExecutionException stopped) { running.remove(id); }
        }
        if (candidates.size() < idle) before = 0;
    }
    private void supplement(Long id) {
        try { backfill.supplement(id); }
        catch (RuntimeException error) {
            log.warn("Display supplement failed. version_id={} type={}", id, error.getClass().getSimpleName());
        } finally { running.remove(id); }
    }
    private void build(Long id) {
        DocumentDetailSnapshotStore.Claim claim = null;
        try {
            claim = store.claim(id);
            if (claim != null) store.complete(claim, builder.build(id));
        } catch (RuntimeException error) {
            if (claim != null) store.fail(claim);
            log.warn("Detail snapshot build failed. version_id={} type={}", id, error.getClass().getSimpleName());
        } finally { running.remove(id); }
    }
    @PreDestroy void close() { executor.shutdownNow(); }
}
