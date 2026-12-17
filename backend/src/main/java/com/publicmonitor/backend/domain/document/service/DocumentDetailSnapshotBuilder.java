package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.analysis.repository.DocumentAnalysisRepository;
import com.publicmonitor.backend.domain.document.repository.*;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.Preparation;
import java.util.Comparator;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.Proposal;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.ParticipationGuide;
import java.util.List;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.ObjectMapper;

@lombok.extern.slf4j.Slf4j @Service @RequiredArgsConstructor
@org.springframework.context.annotation.Lazy
public class DocumentDetailSnapshotBuilder {
    private final DocumentVersionRepository versions;
    private final DocumentAttachmentRepository attachments;
    private final DocumentAnalysisRepository analyses;
    private final ParticipationRewriteService participation;
    private final SubmissionNotesService notes;
    private final ObjectMapper mapper;

    @Transactional(readOnly = true)
    public DocumentDetailPayload build(Long versionId) {
        var version = versions.findById(versionId).orElseThrow();
        var files = attachments.findAllByDocumentVersionId(versionId);
        var analysis = analyses.findByDocumentVersionId(versionId).orElse(null);
        Proposal proposal = null;
        if (analysis != null && analysis.getProposalDirection() != null && analysis.getProposalDirection().strip().startsWith("{"))
            proposal = mapper.readValue(PreparationCompatibility.normalize(analysis.getProposalDirection(), mapper), Proposal.class);
        var preparation = proposal == null ? null : proposal.preparation();
        var business = BusinessTypeResolver.diagnose(version.getTitle(), version.getContentText(), files,
                analysis == null ? null : analysis.getComparisonSummary(), proposal == null ? null : proposal.documentType(), mapper);
        log.info("Business type materialized. version_id={} status={} type_code={} decision_reason={} stored_reason={}",
                versionId, business.summary().status(), business.summary().code(), business.decisionReason(), business.storedReason());
        var nature = business.summary().noticeNature();
        ParticipationGuide guide;
        if (nature != null && informational(nature.code(), version.getTitle())) {
            guide = new ParticipationGuide(List.of(), List.of(), List.of(), List.of(), "READY");
        } else {
            var candidates = candidates(version.getContentText(), files, preparation, version.getParticipationRewriteKey());
            guide = participation.resolve(version, candidates.guide(),
                    ParticipationCategorySources.incomplete(version.getContentText(), files), candidates.scopes());
        }
        var submission = SubmissionDocumentResolver.resolveWithSources(version.getContentText(), files, preparation);
        return new DocumentDetailPayload(ResponsibleOrganizationExtractor.extract(version.getContentText(), files),
                notes.resolve(version, submission.attachments(), submission.guide()),
                guide, business.summary());
    }

    ParticipationConditionResolver.Candidates candidates(String body, List<DocumentAttachment> files,
                                                           Preparation preparation, String savedKey) {
        // An unordered database read can change ordinal source ids. Only reuse a full matching request.
        if (savedKey != null && files.size() > 1) {
            var ordered = files.stream().sorted(Comparator.comparing(DocumentAttachment::getDownloadUrl,
                    Comparator.nullsLast(Comparator.naturalOrder()))).toList();
            if (!ordered.equals(files)) {
                var candidate = ParticipationConditionResolver.candidatesWithScopes(body, ordered, preparation);
                var input = ParticipationRewriteProjection.input(candidate.guide(), false, candidate.scopes());
                if (savedKey.equals(participation.fingerprint(input.request()))) return candidate;
            }
        }
        return ParticipationConditionResolver.candidatesWithScopes(body, files, preparation);
    }

    static boolean informational(String nature, String title) {
        return Set.of("ADMINISTRATIVE", "REGULATION", "RESULT").contains(nature)
                && (title == null || !title.replaceAll("\\s+", "").matches(".*(?:추가모집|신규모집|재공모|신청접수|참가신청).*"));
    }
}
