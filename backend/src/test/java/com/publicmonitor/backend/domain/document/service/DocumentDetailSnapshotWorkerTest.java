package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.repository.DocumentDetailSnapshotRepository;
import java.time.Clock;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.data.domain.PageRequest;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.*;

class DocumentDetailSnapshotWorkerTest {
    @Test
    void idleSlotSupplementsSavedPagesWithoutRebuildingTheDisplay() {
        var snapshots = mock(DocumentDetailSnapshotRepository.class);
        var store = mock(DocumentDetailSnapshotStore.class);
        var builder = mock(DocumentDetailSnapshotBuilder.class);
        var pages = mock(DocumentDetailBackfill.class);
        var worker = new DocumentDetailSnapshotWorker(snapshots, store, builder, pages, Clock.systemUTC());
        when(snapshots.findDue(any(), eq(DocumentDetailSnapshotStore.POLICY), eq(PageRequest.of(0, 2))))
                .thenReturn(List.of(20L));
        when(snapshots.findSupplementCandidates(Long.MAX_VALUE, PageRequest.of(0, 1))).thenReturn(List.of(10L));
        try {
            worker.refresh();
            verify(store, timeout(3000)).claim(20L);
            verify(pages, timeout(3000)).supplement(10L);
            verify(store, never()).claim(10L);
            verifyNoInteractions(builder);
        } finally {
            worker.close();
        }
    }
}
