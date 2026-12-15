package com.publicmonitor.backend.domain.document.service;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

import com.publicmonitor.backend.domain.document.client.PythonProposalWriterClient;
import com.publicmonitor.backend.domain.document.client.dto.PythonProposalWriteRequest;
import com.publicmonitor.backend.domain.document.entity.ProposalTemplateSnapshot;
import com.publicmonitor.backend.domain.document.exception.DocumentDetectionException;
import com.publicmonitor.backend.domain.document.repository.ProposalTemplateSnapshotRepository;
import com.publicmonitor.backend.domain.document.web.dto.ProposalTemplateResponse;
import com.publicmonitor.backend.domain.document.web.dto.ProposalTemplateResponse.VerifiedSection;
import java.util.HashMap;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;

class ProposalInspectionServiceTest {
    private final ProposalTemplateSnapshotRepository snapshots = mock(ProposalTemplateSnapshotRepository.class);
    private final PythonProposalWriterClient writer = mock(PythonProposalWriterClient.class);
    private final ProposalInspectionService service = new ProposalInspectionService(writer, snapshots, new ObjectMapper());
    private final PythonProposalWriteRequest input = new PythonProposalWriteRequest("공고", "", "계획서.hwp", "실증 목표");
    private final ProposalTemplateResponse writable = new ProposalTemplateResponse("WRITABLE",
            List.of("실증 목표", "추진 일정"), "", List.of(
            new VerifiedSection("실증 목표", "실증 목표", "실제 작성 항목입니다."),
            new VerifiedSection("추진 일정", "추진 일정", "확인한 표의 항목입니다.")), "추진 일정");

    @Test
    void successfulRefreshReplacesOnlyTheNegativeAndReusesVerifiedEvidence() {
        var saved = new HashMap<String, ProposalTemplateSnapshot>();
        when(snapshots.findById(anyString())).thenAnswer(c -> Optional.ofNullable(saved.get(c.getArgument(0))));
        when(snapshots.save(any())).thenAnswer(c -> {
            ProposalTemplateSnapshot row = c.getArgument(0);
            saved.put(row.getInputHash(), row);
            return row;
        });
        var empty = new ProposalTemplateResponse("NOT_WRITABLE", List.of(), "");
        when(writer.inspect(input, false)).thenReturn(empty);
        when(writer.inspect(input, true)).thenReturn(writable);
        assertThat(service.inspect(input, false)).isEqualTo(empty);
        assertThat(service.inspect(input, false)).isEqualTo(empty);
        assertThat(service.inspect(input, true)).isEqualTo(writable);
        assertThat(service.inspect(input, false)).isEqualTo(writable);
        var selected = service.select(input, List.of("추진 일정"));
        assertThat(selected.selectedTitles()).containsExactly("추진 일정");
        assertThat(selected.templateText()).isEqualTo("실증 목표\n\n추진 일정");
        assertThat(selected.verifiedSections()).isEqualTo(writable.verifiedSections());
        assertThat(service.withOriginalSupplement(input).verifiedSections()).isEmpty();
        for (var invalid : List.of(List.of("위조"), List.of("추진 일정", "추진 일정"))) {
            assertThatThrownBy(() -> service.select(input, invalid)).isInstanceOf(DocumentDetectionException.class);
        }
        verify(writer).inspect(input, false);
        verify(writer).inspect(input, true);
        verifyNoMoreInteractions(writer);
        assertThat(saved).hasSize(1);
    }

    @Test
    void failedChecksNeverBecomeNegativeSnapshots() {
        when(writer.inspect(input, false)).thenReturn(ProposalTemplateResponse.unavailable(),
                new ProposalTemplateResponse("WRITABLE", List.of("근거 없는 항목"), ""));
        assertThat(service.inspect(input, false).status()).isEqualTo("UNAVAILABLE");
        assertThat(service.inspect(input, false).status()).isEqualTo("UNAVAILABLE");
        verify(snapshots, never()).save(any());
    }
}
