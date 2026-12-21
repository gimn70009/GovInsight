package com.publicmonitor.backend.domain.analysis.service;
import com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsData.Preset;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
public final class OpportunitySettingsMetadata {
    public static final int CURRENT_SCORING_POLICY_VERSION = 3;
    private OpportunitySettingsMetadata() {}
    public static long revision(String assessment, ObjectMapper mapper) {
        if (assessment == null || assessment.isBlank()) return 0;
        try { return mapper.readTree(assessment).path("settingsRevision").asLong(0); }
        catch (RuntimeException e) { return 0; }
    }
    public static Preset preset(JsonNode node) {
        try { return Preset.valueOf(node.path("preset").asString("FIT")); }
        catch (IllegalArgumentException e) { return Preset.FIT; }
    }
    public static int scoringPolicyVersion(String assessment, ObjectMapper mapper) {
        if (assessment == null || assessment.isBlank()) return 0;
        try { return mapper.readTree(assessment).path("scoringPolicyVersion").asInt(0); }
        catch (RuntimeException e) { return 0; }
    }
    public static boolean requiresScoringUpgrade(String assessment, ObjectMapper mapper,
                                                 boolean reviewSavedProfile, String proposal) {
        int version = scoringPolicyVersion(assessment, mapper);
        if (version == 0) return true;
        if (!reviewSavedProfile || version >= CURRENT_SCORING_POLICY_VERSION) return false;
        if (version == 1) return true;
        // Do not replay paid analyses of general announcements and selection results.
        if (proposal == null || proposal.isBlank()) return false;
        try {
            String type = mapper.readTree(proposal).path("documentType").asString("");
            return "PROPOSAL_REQUEST".equals(type) || "BUSINESS_NOTICE".equals(type);
        } catch (RuntimeException ignored) {
            return false;
        }
    }
}
