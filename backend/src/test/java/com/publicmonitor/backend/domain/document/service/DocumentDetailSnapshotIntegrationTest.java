package com.publicmonitor.backend.domain.document.service;

import static org.assertj.core.api.Assertions.assertThat;
import com.publicmonitor.backend.domain.document.entity.*;
import com.publicmonitor.backend.domain.document.repository.*;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.*;
import com.publicmonitor.backend.domain.monitoring.entity.MonitoringSource;
import com.publicmonitor.backend.global.config.JpaAuditingConfig;
import jakarta.persistence.EntityManager;
import java.time.*;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.*;
import org.springframework.data.domain.PageRequest;
import org.springframework.test.util.ReflectionTestUtils;
import tools.jackson.databind.ObjectMapper;

@DataJpaTest(properties = {
    "spring.datasource.url=jdbc:h2:mem:detailsnapshot;MODE=Oracle;DB_CLOSE_DELAY=-1",
    "spring.datasource.driver-class-name=org.h2.Driver", "spring.datasource.username=sa", "spring.datasource.password=",
    "spring.jpa.hibernate.ddl-auto=create-drop", "spring.jpa.database-platform=org.hibernate.dialect.H2Dialect",
    "app.local-admin.enabled=false", "app.monitoring.schedule.enabled=false"
})
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({JpaAuditingConfig.class, DocumentDetailSnapshotIntegrationTest.Config.class, DocumentDetailSnapshotEvents.class})
class DocumentDetailSnapshotIntegrationTest {
    @org.springframework.boot.test.context.TestConfiguration static class Config {
        @Bean ObjectMapper mapper() { return new ObjectMapper(); }
        @Bean Clock clock() { return Clock.system(ZoneId.of("Asia/Seoul")); }
    }
    @Autowired EntityManager em;
    @Autowired DocumentDetailSnapshotRepository snapshots;
    @Autowired DocumentVersionRepository versions;
    @Autowired com.publicmonitor.backend.domain.analysis.repository.DocumentAnalysisRepository analyses;
    @Autowired DocumentAttachmentRepository attachments;
    @Autowired ObjectMapper mapper;
    @Autowired ApplicationEventPublisher events;
    @Autowired PlatformTransactionManager transactions;
    private final Clock clock = Clock.fixed(Instant.parse("2026-11-24T00:00:00Z"), ZoneId.of("Asia/Seoul"));
    private LocalDateTime now() { return LocalDateTime.now(clock); }
    private DocumentDetailSnapshotStore store() { return new DocumentDetailSnapshotStore(snapshots, versions, mapper, clock); }
    private DocumentDetailSnapshotReader reader() { return new DocumentDetailSnapshotReader(snapshots, mapper); }
    private Long version() {
        var source = MonitoringSource.create("기관", "공고", null, "https://example.org/" + java.util.UUID.randomUUID(), null, 2, true);
        em.persist(source);
        var doc = Document.create(source, "https://example.org/notice/" + java.util.UUID.randomUUID(), "1", now()); em.persist(doc);
        var version = DocumentVersion.create(doc, 1, "지원사업", "저장된 원문", "a".repeat(64), now(), 0, now()); em.persist(version);
        em.flush(); return version.getId();
    }
    private DocumentDetailPayload ready(String name) {
        return new DocumentDetailPayload(List.of(new ResponsibleOrganization(name, "주관기관", "NOTICE_BODY", null, name)),
                new SubmissionGuide(List.of(), List.of(), "READY"),
                new ParticipationGuide(List.of(), List.of(), List.of(), List.of(), "PARTIAL"), null);
    }
    @Test void recoverOnlyUnresolvedBusinessTypeWithoutRegeneratingOtherFields() {
        Long id = version();
        var version = versions.findById(id).orElseThrow();
        ReflectionTestUtils.setField(version, "contentText", "지원 규모\n구분 R&D\n지원규모 총 8억원");
        var store = store();
        store.enqueueMissing(id);
        var previous = ready("진흥원");
        var pending = new BusinessTypeSummary("REVIEW_REQUIRED", null, null, null, "확인 필요", List.of(), List.of());
        assertThat(store.complete(store.claim(id), new DocumentDetailPayload(previous.responsibleOrganizations(),
                previous.submissionGuide(), previous.participationGuide(), pending))).isTrue();
        em.flush(); em.clear();
        assertThat(snapshots.findSupplementCandidates(Long.MAX_VALUE, PageRequest.of(0, 2))).contains(id);
        var task = new DocumentDetailBackfill(snapshots, attachments, analyses, mapper);
        task.supplement(id);
        em.flush(); em.clear();
        var current = reader().read(id);
        assertThat(current.businessType().code()).isEqualTo("RND");
        assertThat(current.submissionGuide()).isEqualTo(previous.submissionGuide());
        assertThat(current.participationGuide()).isEqualTo(previous.participationGuide());
        assertThat(current.responsibleOrganizations()).isEqualTo(previous.responsibleOrganizations());
        assertThat(snapshots.findSupplementCandidates(Long.MAX_VALUE, PageRequest.of(0, 2))).doesNotContain(id);
    }

    @Test void oldSignatureInstructionDisappearsOnReadWithoutRebuildingTheSnapshot() {
        Long id = version();
        var store = store();
        store.enqueueMissing(id);
        var previous = ready("한국전자통신연구원");
        var instruction = new ResponsibleOrganization("대표자는 참여연구원", "주관기관", "ATTACHMENT",
                "사업공고.hwpx", "* 주관기관 대표자는 참여연구원이 아닌 경우에도 반드시 작성");
        var saved = new DocumentDetailPayload(List.of(instruction, previous.responsibleOrganizations().getFirst()),
                previous.submissionGuide(), previous.participationGuide(), previous.businessType());
        assertThat(store.complete(store.claim(id), saved)).isTrue();
        em.flush(); em.clear();
        assertThat(reader().read(id)).isEqualTo(previous);
        assertThat(snapshots.findById(id).orElseThrow().getPayloadJson()).isEqualTo(mapper.writeValueAsString(saved));
    }

    @Test void missingSnapshotReadsNeverEnqueueOrWrite() {
        Long id = version();
        assertThat(reader().read(id).participationGuide().rewriteStatus()).isEqualTo("PENDING");
        assertThat(reader().read(id).submissionGuide().notesStatus()).isEqualTo("PENDING");
        assertThat(snapshots.count()).isZero();
        assertThat(snapshots.findMissing(PageRequest.of(0, 10))).contains(id);
    }
    @Test void persistedPayloadSurvivesRestartAndMetadataReadDoesNotLoadRawText() {
        Long id = version();
        var file = DocumentAttachment.create(versions.getReferenceById(id), "공고.pdf", "https://example.org/file", "pdf", "application/pdf",
                10L, "b".repeat(64), "원문".repeat(10000), AttachmentParseStatus.COMPLETED, null); em.persist(file);
        var store = store(); store.enqueueMissing(id); var claim = store.claim(id);
        assertThat(store.complete(claim, ready("가람진흥원"))).isTrue(); em.flush(); em.clear();
        assertThat(new DocumentDetailSnapshotReader(snapshots, mapper).read(id)).isEqualTo(ready("가람진흥원"));
        assertThat(reader().read(id)).isEqualTo(ready("가람진흥원"));
        assertThat(attachments.findMetadataByDocumentVersionId(id)).singleElement().satisfies(a -> assertThat(a.getFileName()).isEqualTo("공고.pdf"));
        assertThat(snapshots.findDue(now(), DocumentDetailSnapshotStore.POLICY, PageRequest.of(0, 10))).isEmpty();
    }
    @Test void supplementsOnlyMissingParticipationPagesInCompletedDisplays() {
        Long id = version();
        String quote = "제조기반 중소기업만 신청할 수 있습니다.";
        var file = DocumentAttachment.create(versions.getReferenceById(id), "공고.hwpx", "https://example.org/file",
                "hwpx", null, 10L, "c".repeat(64), "□ 지원 대상\n" + quote, AttachmentParseStatus.COMPLETED, null)
                .recordPageTexts("""
                        {"converted":true,"pages":[["표지"],["제조기반 중소기업만 신청할 수 있습니다."]]}
                        """);
        em.persist(file);
        em.persist(DocumentAttachment.create(versions.getReferenceById(id), "공고.hwpx", "https://example.org/other",
                "hwpx", null, 20L, "d".repeat(64), "다른 첨부 문서", AttachmentParseStatus.COMPLETED, null));
        var original = new RequirementSource("ATTACHMENT", "공고.hwpx", "□ 지원 대상", null, "□ 지원 대상\n" + quote);
        var known = new RequirementSource("ATTACHMENT", "공고.hwpx", "안내", "1쪽", "표지");
        var rule = new ParticipationRule("BASIC", "신청 주체", quote, null, null, List.of(), List.of(), List.of(),
                List.of(), List.of(original, known));
        var entry = new ParticipationCriterionEntry(rule, null, null, List.of(), "VERIFIED", List.of(quote));
        var row = new ParticipationCriterionRow("BUSINESS_FORM", "신청 주체", "STATED", List.of(entry));
        var category = new ParticipationCategory("COMPANY_REQUIREMENTS", "신청 자격", List.of(row));
        var guide = new ParticipationGuide(List.of(), List.of(rule), List.of(), List.of(category), "PARTIAL");
        var other = ready("가람진흥원");
        var store = store();
        store.enqueueMissing(id);
        store.complete(store.claim(id), new DocumentDetailPayload(other.responsibleOrganizations(), other.submissionGuide(), guide, null));
        em.flush(); em.clear();
        assertThat(snapshots.findSupplementCandidates(Long.MAX_VALUE, PageRequest.of(0, 2))).contains(id);
        assertThat(snapshots.findSupplementCandidates(id, PageRequest.of(0, 2))).doesNotContain(id);
        var task = new DocumentDetailBackfill(snapshots, attachments, analyses, mapper);
        task.supplement(id);
        em.flush(); em.clear();
        var result = reader().read(id);
        var display = result.participationGuide();
        var updated = display.categories().getFirst().rows().getFirst().entries().getFirst();
        assertThat(updated.rule().sources().getFirst().location()).isEqualTo("변환본 2쪽");
        assertThat(updated.rule().sources().getFirst().attachmentUrl()).isEqualTo("https://example.org/file");
        assertThat(updated.rule().sources().getLast()).isEqualTo(known);
        assertThat(updated.supportingQuotes()).containsExactly(quote);
        assertThat(display.rules()).containsExactly(updated.rule());
        assertThat(display.rewriteStatus()).isEqualTo("PARTIAL");
        assertThat(result.responsibleOrganizations()).isEqualTo(other.responsibleOrganizations());
        assertThat(result.submissionGuide()).isEqualTo(other.submissionGuide());
        task.supplement(id);
        assertThat(reader().read(id)).isEqualTo(result);
        assertThat(snapshots.findDue(now(), DocumentDetailSnapshotStore.POLICY, PageRequest.of(0, 10))).isEmpty();
        snapshots.invalidate(id, now());
        em.flush(); em.clear();
        assertThat(snapshots.findSupplementCandidates(Long.MAX_VALUE, PageRequest.of(0, 2))).doesNotContain(id);
    }
    @Test void existingSubmissionGetsPdfLinkWithoutCopyingTheHwpPage() {
        Long id = version();
        String quote = "사업계획서 1부를 제출합니다.";
        for (String format : List.of("pdf", "hwpx")) {
            em.persist(DocumentAttachment.create(versions.getReferenceById(id), "공고." + format, "https://example.org/" + format,
                    format, null, 10L, "c".repeat(64), quote, AttachmentParseStatus.COMPLETED, null));
        }
        var source = new RequirementSource("ATTACHMENT", "공고.hwpx", "제출서류", "변환본 4쪽", quote);
        var item = new SubmissionDocument("사업계획서", "", "MANDATORY", null, null, source);
        var guide = new SubmissionGuide(List.of(item), List.of(), "READY");
        var store = store();
        store.enqueueMissing(id);
        store.complete(store.claim(id), new DocumentDetailPayload(List.of(), guide, ready("기관").participationGuide(), null));
        em.flush(); em.clear();
        assertThat(snapshots.findSupplementCandidates(Long.MAX_VALUE, PageRequest.of(0, 10))).contains(id);
        var task = new DocumentDetailBackfill(snapshots, attachments, analyses, mapper);
        task.supplement(id);
        em.flush(); em.clear();
        var displayed = reader().read(id).submissionGuide().documents().getFirst().source();
        assertThat(displayed.location()).isEqualTo("변환본 4쪽");
        assertThat(displayed.preferredPdf()).isEqualTo(new PdfReference("공고.pdf", "https://example.org/pdf", null));
    }
    @Test void existingSubmissionRecoversOnlyMissingPageWithoutRebuildingTheGuide() {
        Long id = version();
        String quote = "사업계획서 1부를 제출합니다.";
        em.persist(DocumentAttachment.create(versions.getReferenceById(id), "안내.hwpx", "https://example.org/guide",
                "hwpx", null, 10L, "c".repeat(64), quote, AttachmentParseStatus.COMPLETED, null)
                .recordPageTexts("{\"converted\":true,\"pages\":[[\"표지\"],[\"" + quote + "\"]]}"));
        var source = new RequirementSource("ATTACHMENT", "안내.hwpx", "제출서류", "표의 3행", quote);
        var item = new SubmissionDocument("사업계획서", "", "MANDATORY", null, null, source);
        var guide = new SubmissionGuide(List.of(item), List.of(), "READY");
        var store = store();
        store.enqueueMissing(id);
        store.complete(store.claim(id), new DocumentDetailPayload(List.of(), guide, ready("기관").participationGuide(), null));
        em.flush(); em.clear();
        var task = new DocumentDetailBackfill(snapshots, attachments, analyses, mapper);
        task.supplement(id);
        em.flush(); em.clear();
        var result = reader().read(id);
        assertThat(result.submissionGuide().documents().getFirst().source().location()).isEqualTo("변환본 2쪽 · 표의 3행");
        task.supplement(id);
        assertThat(reader().read(id)).isEqualTo(result);
    }

    @Test void storedSubmissionUsesThePrintedFolioAfterRestart() {
        Long id = version();
        String quote = "사업 신청서 1부";
        em.persist(DocumentAttachment.create(versions.getReferenceById(id), "안내.hwpx", "https://example.org/guide",
                "hwpx", null, 10L, "c".repeat(64), quote, AttachmentParseStatus.COMPLETED, null)
                .recordPageTexts("""
                        {"converted":true,"pages":[["표지"],["사업 신청서 1부\\n-1-"],["본문\\n- 2 -"]]}
                        """));
        var source = new RequirementSource("ATTACHMENT", "안내.hwpx", "제출서류", "변환본 2쪽 · 표의 3행", quote);
        var item = new SubmissionDocument(quote, "", "MANDATORY", null, null, source);
        var guide = new SubmissionGuide(List.of(item), List.of(), "READY");
        var store = store();
        store.enqueueMissing(id);
        store.complete(store.claim(id), new DocumentDetailPayload(List.of(), guide, ready("기관").participationGuide(), null));
        em.flush(); em.clear();
        var task = new DocumentDetailBackfill(snapshots, attachments, analyses, mapper);
        task.supplement(id);
        em.flush(); em.clear();
        var result = reader().read(id);
        assertThat(result.submissionGuide().documents().getFirst().source().location()).isEqualTo("1쪽 · 표의 3행");
        task.supplement(id);
        assertThat(reader().read(id)).isEqualTo(result);
    }

    @Test void storedVisualDuplicateIsRemovedOnlyWhenOriginalSurvives() {
        Long id = version();
        String visual = SubmissionTableReadingsTest.table(SubmissionTableReadingsTest.SPLIT + "\n" + SubmissionTableReadingsTest.OTHER);
        String local = SubmissionTableReadingsTest.table(SubmissionTableReadingsTest.MERGED + "\n" + SubmissionTableReadingsTest.OTHER);
        String name = "안내.hwpx";
        em.persist(DocumentAttachment.create(versions.getReferenceById(id), name, "https://example.org/guide",
                "hwpx", null, 10L, "c".repeat(64), SubmissionTableReadingsTest.readings(visual, local),
                AttachmentParseStatus.COMPLETED, null));
        var seen = StructuredSubmissionTable.read(visual, name).documents();
        var original = StructuredSubmissionTable.read(local, name).documents();
        var guide = new SubmissionGuide(List.of(seen.getFirst(), seen.getLast(), original.getFirst()), List.of(), "READY");
        var store = store();
        store.enqueueMissing(id);
        store.complete(store.claim(id), new DocumentDetailPayload(List.of(), guide, ready("기관").participationGuide(), null));
        em.flush(); em.clear();
        var task = new DocumentDetailBackfill(snapshots, attachments, analyses, mapper);
        task.supplement(id);
        em.flush(); em.clear();
        var result = reader().read(id);
        var other = original.getLast();
        var located = new RequirementSource("ATTACHMENT", name, "제출서류 표", "변환본 30쪽 · 표의 4행",
                SubmissionTableReadingsTest.OTHER);
        assertThat(result.submissionGuide().documents()).containsExactly(original.getFirst(),
                new SubmissionDocument(other.title(), other.detail(), other.requirementLevel(), other.stage(),
                        other.appliesTo(), located, other.documentNames(), other.conditions(), other.formats()));
        task.supplement(id);
        assertThat(reader().read(id)).isEqualTo(result);
    }

    @Test void sourceChangeCannotBeOverwrittenByAnOlderBuilder() {
        Long id = version(); var store = store(); store.enqueueMissing(id); var old = store.claim(id); em.flush();
        snapshots.invalidate(id, now()); em.clear();
        var current = store.claim(id); em.flush();
        assertThat(store.complete(old, ready("이전 결과"))).isFalse();
        assertThat(store.complete(current, ready("새 결과"))).isTrue(); em.clear();
        assertThat(reader().read(id)).isEqualTo(ready("새 결과"));
    }
    @Test void paidResultFinishesInvalidateInSameTransactionAndStaleResultsDoNot() {
        Long id = version(); var store = store(); store.enqueueMissing(id);
        store.complete(store.claim(id), ready("기존 결과")); em.flush(); em.clear();
        assertThat(versions.claimParticipationRewrite(id, "current", null, "pending")).isEqualTo(1);
        var writes = new ParticipationRewriteStore(versions, snapshots);
        writes.finish(id, "old", "stale"); em.clear();
        assertThat(snapshots.findById(id).orElseThrow().getState()).isEqualTo(DocumentDetailSnapshot.State.READY);
        writes.finish(id, "current", "ready"); em.clear();
        assertThat(snapshots.findById(id).orElseThrow().getState()).isEqualTo(DocumentDetailSnapshot.State.QUEUED);
        assertThat(reader().read(id).responsibleOrganizations().getFirst().name()).isEqualTo("기존 결과");
        assertThat(reader().read(id).participationGuide().rewriteStatus()).isEqualTo("PENDING");
        assertThat(versions.claimSubmissionNotes(id, "notes", null, "pending")).isEqualTo(1);
        long revision = snapshots.findById(id).orElseThrow().getRevision();
        new SubmissionNotesStore(versions, snapshots).finish(id, "notes", "ready"); em.clear();
        assertThat(snapshots.findById(id).orElseThrow().getRevision()).isEqualTo(revision + 1);
    }
    @Test void crashesAndFailuresAreBoundedAndDoNotLeaveTheBrowserPollingForever() {
        Long id = version(); var store = store(); store.enqueueMissing(id);
        for (int attempt = 0; attempt < 3; attempt++) {
            var row = snapshots.findById(id).orElseThrow();
            ReflectionTestUtils.setField(row, "availableAt", now().minusSeconds(1)); em.flush();
            var claim = store.claim(id); assertThat(claim).isNotNull(); em.flush();
            store.fail(claim); em.clear();
        }
        assertThat(snapshots.findById(id).orElseThrow().getState()).isEqualTo(DocumentDetailSnapshot.State.FAILED);
        assertThat(store.claim(id)).isNull();
        assertThat(reader().read(id).participationGuide().rewriteStatus()).isEqualTo("UNAVAILABLE");
    }
    @Test void lostModelCallbackRefreshesStoredPendingAfterDeadline() {
        Long id = version(); var store = store(); store.enqueueMissing(id);
        store.complete(store.claim(id), DocumentDetailPayload.empty("PENDING")); em.flush(); em.clear();
        assertThat(snapshots.findDue(now(), DocumentDetailSnapshotStore.POLICY, PageRequest.of(0, 10))).isEmpty();
        assertThat(snapshots.findDue(now().plusMinutes(4), DocumentDetailSnapshotStore.POLICY, PageRequest.of(0, 10))).contains(id);
    }
    @Test void pendingRegenerationKeepsPreviouslyStoredSectionsUntilReplacementIsReady() {
        Long id = version(); var store = store(); store.enqueueMissing(id);
        var rule = new ParticipationRule("BASIC", "자격", "기존 신청 조건", null, null,
                List.of(), List.of(), List.of(), List.of(), List.of());
        var old = new DocumentDetailPayload(List.of(),
                new SubmissionGuide(List.of(), List.of(new SubmissionNote("기존 제출 안내", null, null)), "READY"),
                new ParticipationGuide(List.of(), List.of(rule), List.of(), List.of(), "PARTIAL"), null);
        store.complete(store.claim(id), old); em.flush(); em.clear();
        snapshots.invalidate(id, now()); em.clear();
        store.complete(store.claim(id), DocumentDetailPayload.empty("PENDING")); em.clear();
        var stored = reader().read(id);
        assertThat(stored.participationGuide().rules()).containsExactly(rule);
        assertThat(stored.submissionGuide().notes()).isEqualTo(old.submissionGuide().notes());
        assertThat(stored.participationGuide().rewriteStatus()).isEqualTo("PENDING");
        assertThat(snapshots.findDue(now().plusMinutes(4), DocumentDetailSnapshotStore.POLICY, PageRequest.of(0, 10))).contains(id);
    }
    @Test void corruptStoredDisplayReturnsTerminalStateWithoutRunningAJob() {
        Long id = version(); var store = store(); store.enqueueMissing(id);
        var claim = store.claim(id); em.flush();
        snapshots.complete(id, claim.revision(), claim.token(), "{broken", now().plusYears(1)); em.clear();
        assertThat(reader().read(id).submissionGuide().notesStatus()).isEqualTo("UNAVAILABLE");
        assertThat(snapshots.findById(id).orElseThrow().getState()).isEqualTo(DocumentDetailSnapshot.State.READY);
    }
    @Test void expiredWorkerLeaseIsRecoveredButRepeatedCrashesStop() {
        Long id = version(); var store = store(); store.enqueueMissing(id);
        var first = store.claim(id); em.flush();
        assertThat(store.claim(id)).isNull();
        for (int attempt = 1; attempt <= 3; attempt++) {
            var later = new DocumentDetailSnapshotStore(snapshots, versions, mapper,
                    Clock.offset(clock, Duration.ofMinutes(attempt * 4L)));
            assertThat(snapshots.findDue(now().plusMinutes(attempt * 4L), DocumentDetailSnapshotStore.POLICY,
                    PageRequest.of(0, 10))).contains(id);
            if (attempt < 3) assertThat(later.claim(id)).isNotNull();
            else assertThat(later.claim(id)).isNull();
            em.flush();
        }
        assertThat(store.complete(first, ready("만료된 작업"))).isFalse();
        em.clear();
        assertThat(snapshots.findById(id).orElseThrow().getState()).isEqualTo(DocumentDetailSnapshot.State.FAILED);
    }
    @ParameterizedTest
    @ValueSource(strings = {"COLLECTION", "ANALYSIS", "PROPOSAL"})
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void sourceEventsQueueOnlyWhenTheirTransactionCommits(String kind) {
        var tx = new TransactionTemplate(transactions);
        var fixture = tx.execute(status -> {
            Long id = version(); var version = versions.findById(id).orElseThrow();
            var run = com.publicmonitor.backend.domain.monitoring.entity.MonitoringRun.create(
                    com.publicmonitor.backend.domain.monitoring.entity.MonitoringTriggerType.MANUAL, 1, now()); em.persist(run);
            var runSource = com.publicmonitor.backend.domain.monitoring.entity.MonitoringRunSource.create(run,
                    version.getDocument().getMonitoringSource()); em.persist(runSource);
            var detection = DocumentDetection.create(runSource, version.getDocument(), version, DocumentChangeType.NEW_DOCUMENT, now());
            em.persist(detection);
            var store = store(); store.enqueueMissing(id); store.complete(store.claim(id), ready("기존 결과"));
            return new Long[]{id, detection.getId(), runSource.getId(), run.getId(), version.getDocument().getId(),
                    version.getDocument().getMonitoringSource().getId()};
        });
        try {
            Object event = switch (kind) {
                case "COLLECTION" -> new com.publicmonitor.backend.domain.analysis.event.CollectionStoredEvent(fixture[3]);
                case "ANALYSIS" -> new com.publicmonitor.backend.domain.analysis.event.AnalysisStoredEvent(fixture[3]);
                default -> new com.publicmonitor.backend.domain.report.event.ProposalCompletedEvent(fixture[3]);
            };
            tx.executeWithoutResult(status -> { events.publishEvent(event); status.setRollbackOnly(); });
            assertThat(snapshots.findById(fixture[0]).orElseThrow().getState()).isEqualTo(DocumentDetailSnapshot.State.READY);
            tx.executeWithoutResult(status -> {
                events.publishEvent(event);
                assertThat(snapshots.findById(fixture[0]).orElseThrow().getState()).isEqualTo(DocumentDetailSnapshot.State.READY);
            });
            var stored = snapshots.findById(fixture[0]).orElseThrow();
            assertThat(stored.getState()).isEqualTo(DocumentDetailSnapshot.State.QUEUED);
            assertThat(stored.getRevision()).isEqualTo(1);
            assertThat(reader().read(fixture[0]).responsibleOrganizations().getFirst().name()).isEqualTo("기존 결과");
        } finally {
            tx.executeWithoutResult(status -> {
                em.remove(em.find(DocumentDetailSnapshot.class, fixture[0]));
                em.remove(em.find(DocumentDetection.class, fixture[1]));
                em.remove(em.find(com.publicmonitor.backend.domain.monitoring.entity.MonitoringRunSource.class, fixture[2]));
                em.remove(em.find(com.publicmonitor.backend.domain.monitoring.entity.MonitoringRun.class, fixture[3]));
                em.remove(em.find(DocumentVersion.class, fixture[0]));
                em.remove(em.find(Document.class, fixture[4]));
                em.remove(em.find(MonitoringSource.class, fixture[5]));
            });
        }
    }
}
