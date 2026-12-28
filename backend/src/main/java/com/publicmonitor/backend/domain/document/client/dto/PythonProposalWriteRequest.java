package com.publicmonitor.backend.domain.document.client.dto;

import java.util.List;
import com.publicmonitor.backend.domain.document.web.dto.ProposalTemplateResponse;
import com.publicmonitor.backend.domain.document.web.dto.ProposalTemplateResponse.VerifiedSection;
import com.publicmonitor.backend.domain.document.web.dto.ProposalWriteResponse;

public record PythonProposalWriteRequest(String title, String noticeText, String fileName, String templateText,
        String generationId, String feedback, List<PreviousSection> previousSections,
        com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsSnapshot evaluationSettings,
        List<String> selectedTitles, List<VerifiedSection> verifiedSections, String fileHash) {
    public PythonProposalWriteRequest(String title, String noticeText, String fileName, String templateText,
            String generationId, String feedback, List<PreviousSection> previousSections) {
        this(title, noticeText, fileName, templateText, generationId, feedback, previousSections, null, null, List.of(), "");
    }
    public PythonProposalWriteRequest withEvaluationSettings(
            com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsSnapshot settings) {
        return new PythonProposalWriteRequest(title, noticeText, fileName, templateText, generationId,
                feedback, previousSections, settings, selectedTitles, verifiedSections, fileHash);
    }
    public PythonProposalWriteRequest forAttachment(String hash) {
        return new PythonProposalWriteRequest(title, noticeText, fileName, templateText, generationId,
                feedback, previousSections, evaluationSettings, selectedTitles, verifiedSections, hash);
    }

    public PythonProposalWriteRequest selected(List<String> titles, ProposalTemplateResponse inspection) {
        var text = inspection.supplement().isBlank() ? templateText : templateText + "\n\n" + inspection.supplement();
        return new PythonProposalWriteRequest(title, noticeText, fileName, text, generationId,
                feedback, previousSections, evaluationSettings, titles,
                titles == null ? List.of() : inspection.verifiedSections(), fileHash);
    }

    public record PreviousSection(String title, String body, String sourceQuote, String selectionReason) {}
    public PythonProposalWriteRequest(String title, String noticeText, String fileName, String templateText) {
        this(title, noticeText, fileName, templateText, "", "", List.of());
    }
    public PythonProposalWriteRequest regeneration(String id, String instructions, ProposalWriteResponse previous) {
        return new PythonProposalWriteRequest(title, noticeText, fileName, templateText, id,
                instructions == null ? "" : instructions.strip(),
                previous.sections().stream().map(section -> new PreviousSection(
                        section.title(), section.body(), section.sourceQuote(), section.selectionReason())).toList(),
                evaluationSettings, selectedTitles, verifiedSections, fileHash);
    }
}
