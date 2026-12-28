package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.client.PythonProposalWriterClient;
import com.publicmonitor.backend.domain.document.client.dto.PythonProposalWriteRequest;
import com.publicmonitor.backend.domain.document.entity.ProposalTemplateSnapshot;
import com.publicmonitor.backend.domain.document.exception.DocumentDetectionException;
import com.publicmonitor.backend.domain.document.exception.DocumentDetectionResponseCode;
import com.publicmonitor.backend.domain.document.repository.ProposalTemplateSnapshotRepository;
import com.publicmonitor.backend.domain.document.web.dto.ProposalTemplateResponse;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import lombok.RequiredArgsConstructor;
import org.springframework.context.annotation.Lazy;
import org.springframework.stereotype.Service;
import tools.jackson.databind.ObjectMapper;

@Service
@Lazy
@RequiredArgsConstructor
public class ProposalInspectionService {
    private final PythonProposalWriterClient writer;
    private final ProposalTemplateSnapshotRepository snapshots;
    private final ObjectMapper mapper;
    private final ConcurrentHashMap<String, CompletableFuture<ProposalTemplateResponse>> running =
            new ConcurrentHashMap<>();

    // No company data, feedback or draft prose in the shared inspection cache.
    private String key(PythonProposalWriteRequest input) {
        var policy = input.templateText().contains("\t") ? "proposal-fields-table-v2" : "proposal-fields-v1";
        var data = List.of(policy, input.fileHash(), input.fileName(), input.templateText());
        try {
            var digest = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(digest.digest(mapper.writeValueAsString(data)
                    .getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    public PythonProposalWriteRequest withOriginalSupplement(PythonProposalWriteRequest input) {
        return snapshots.findById(key(input))
                .map(row -> mapper.readValue(row.getOutlineJson(), ProposalTemplateResponse.class))
                .filter(result -> !result.supplement().isBlank())
                .map(result -> input.selected(null, result))
                .orElse(input);
    }

    public ProposalTemplateResponse inspect(PythonProposalWriteRequest input, boolean refresh) {
        String key = key(input);
        var future = new CompletableFuture<ProposalTemplateResponse>();
        var active = running.putIfAbsent(key, future);
        if (active != null) return active.join();
        try {
            var saved = snapshots.findById(key)
                    .map(row -> mapper.readValue(row.getOutlineJson(), ProposalTemplateResponse.class));
            // A late retry from another tab cannot demote a successful inspection.
            if (saved.isPresent() && (!refresh || "WRITABLE".equals(saved.get().status()))) {
                future.complete(saved.get());
                return saved.get();
            }
            var result = writer.inspect(input, refresh);
            if ("WRITABLE".equals(result.status()) && (result.verifiedSections() == null
                    || !result.sectionTitles().equals(result.verifiedSections().stream()
                            .map(ProposalTemplateResponse.VerifiedSection::title).toList()))) {
                result = ProposalTemplateResponse.unavailable();
            }
            if (!"UNAVAILABLE".equals(result.status())) {
                snapshots.save(new ProposalTemplateSnapshot(key, mapper.writeValueAsString(result)));
            }
            future.complete(result);
            return result;
        } catch (RuntimeException | Error e) {
            future.completeExceptionally(e);
            throw e;
        } finally {
            running.remove(key, future);
        }
    }

    public PythonProposalWriteRequest select(PythonProposalWriteRequest input, List<String> titles) {
        if (titles == null) return input;
        var inspection = inspect(input, false);
        if (!"WRITABLE".equals(inspection.status()) || titles.isEmpty()
                || new HashSet<>(titles).size() != titles.size()
                || !inspection.sectionTitles().containsAll(titles)) {
            throw new DocumentDetectionException(DocumentDetectionResponseCode.PROPOSAL_SOURCE_UNAVAILABLE);
        }
        return input.selected(titles, inspection);
    }
}
