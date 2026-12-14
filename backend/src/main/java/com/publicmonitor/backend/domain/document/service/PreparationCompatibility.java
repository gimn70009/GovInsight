package com.publicmonitor.backend.domain.document.service;

import java.util.Locale;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

/** Adapts legacy company inputs for display without modifying stored analyses. */
public final class PreparationCompatibility {
    private PreparationCompatibility() {}

    public static String normalize(String json, ObjectMapper mapper) {
        JsonNode root = mapper.readTree(json);
        if (!(root.path("preparation") instanceof ObjectNode preparation)) return json;
        separateSubmissionReviews(preparation, mapper);
        normalizeRequirementSemantics(preparation, mapper);
        JsonNode inputs = preparation.remove("companyInputs");
        if (inputs == null || !inputs.isArray()) return mapper.writeValueAsString(root);
        ArrayNode agenda = array(preparation, "meetingAgenda", mapper);
        ArrayNode eligibility = array(preparation, "eligibilityChecklist", mapper);
        ArrayNode documents = array(preparation, "submissionDocuments", mapper);
        for (JsonNode item : inputs) {
            String title = item.path("title").asText();
            String compact = title.replaceAll("\\s+", "");
            boolean document = compact.matches(".*(확인서|증명서|계획서|확약서|등기부등본|등록증|현황표|신청서|동의서).*" )
                    && !compact.matches(".*(보유여부|자격|충족여부).*" );
            String origin = item.path("source").path("origin").asText();
            String level = item.path("requirementLevel").asText();
            if (document) {
                appendDistinct(documents, item);
            } else if ((origin.equals("NOTICE_BODY") || origin.equals("ATTACHMENT"))
                    && (level.equals("MANDATORY") || level.equals("CONDITIONAL"))) {
                appendDistinct(eligibility, item);
            } else {
                String text = title + ": " + item.path("detail").asText()
                        + " " + item.path("nextAction").asText();
                JsonNode source = item.path("source");
                if (!source.path("excerpt").asText().isBlank()) {
                    text += " 근거: " + source.path("attachmentName").asText("")
                            + " " + source.path("sectionTitle").asText("")
                            + " " + source.path("location").asText("")
                            + " " + source.path("excerpt").asText();
                }
                boolean exists = false;
                for (JsonNode existing : agenda) {
                    if (key(existing.asText()).equals(key(text))) exists = true;
                }
                if (!exists) agenda.add(text);
            }
        }
        return mapper.writeValueAsString(root);
    }

    private static void normalizeRequirementSemantics(ObjectNode preparation, ObjectMapper mapper) {
        var nonBlocking = new java.util.HashSet<String>();
        for (JsonNode value : preparation.path("submissionDocuments")) {
            if (!(value instanceof ObjectNode item)) continue;
            String section = item.path("source").path("sectionTitle").asText("").replaceAll("\\s+", "");
            if (!section.matches(".*(?:우대|가점).*(?:증빙|서류).*")) continue;
            nonBlocking.add(item.path("title").asText());
            if (!"MANDATORY".equals(item.path("requirementLevel").asText())) continue;
            item.put("requirementLevel", "CONDITIONAL");
            String target = item.path("appliesTo").asText("");
            item.put("appliesTo", SubmissionPreferenceScope.target(target));
            item.put("nextAction", SubmissionPreferenceScope.CONDITION + ", 해당 증빙서류를 준비합니다.");
        }
        if (preparation.path("eligibilityChecklist") instanceof ArrayNode items) {
            for (int i = items.size() - 1; i >= 0; i--) {
                JsonNode item = items.get(i), source = item.path("source");
                String excerpt = source.path("excerpt").asText("").replaceAll("\\s+", "");
                boolean automatic = source.path("sectionTitle").asText().equals("신청자격 및 지원조건 자동 검수");
                boolean age = item.path("title").asText().contains("설립 또는 사업 운영 기간");
                boolean qualification = excerpt.matches(".*(?:신청자격|지원대상|(?:신청|참여)(?:할수|가능)|(?:기업|기관)만(?:신청|참여)).*");
                if (automatic && age && !qualification && excerpt.matches(".*(?:서류|제표|보고서|증명|확인서).*(?:제출|대체).*")) {
                    nonBlocking.add(item.path("title").asText());
                    appendReview(array(preparation, "submissionReviewNotes", mapper),
                            "제출서류 적용 기준: " + source.path("excerpt").asText());
                    items.remove(i);
                }
            }
        }
        if (preparation.path("strategy").path("criticalGaps") instanceof ArrayNode gaps)
            for (int i = gaps.size() - 1; i >= 0; i--)
                if (nonBlocking.contains(gaps.get(i).path("gap").asText())) gaps.remove(i);
    }

    private static void separateSubmissionReviews(ObjectNode preparation, ObjectMapper mapper) {
        if (!(preparation.path("meetingAgenda") instanceof ArrayNode agenda)) return;
        ArrayNode decisions = mapper.createArrayNode();
        ArrayNode reviews = mapper.createArrayNode();
        if (preparation.path("submissionReviewNotes") instanceof ArrayNode existing) {
            for (JsonNode note : existing) appendReview(reviews, note.asText());
        }
        for (JsonNode item : agenda) {
            if (item.asText().strip().matches("(?s)^제출\\s*여부\\s*확인\\s*:.*")) {
                appendReview(reviews, item.asText());
            } else {
                decisions.add(item);
            }
        }
        if (!reviews.isEmpty()) {
            preparation.set("meetingAgenda", decisions);
            preparation.set("submissionReviewNotes", reviews);
        }
    }

    private static void appendReview(ArrayNode reviews, String text) {
        for (String part : text.split("(?=제출\\s*여부\\s*확인\\s*:)")) {
            if (part.isBlank()) continue;
            boolean exists = false;
            for (JsonNode existing : reviews) {
                if (existing.asText().equals(part.strip())) exists = true;
            }
            if (!exists) reviews.add(part.strip());
        }
    }

    private static ArrayNode array(ObjectNode preparation, String name, ObjectMapper mapper) {
        if (preparation.path(name) instanceof ArrayNode array) return array;
        ArrayNode array = mapper.createArrayNode();
        preparation.set(name, array);
        return array;
    }

    private static void appendDistinct(ArrayNode array, JsonNode item) {
        for (JsonNode existing : array) {
            if (existing.equals(item)) return;
        }
        array.add(item);
    }

    private static String key(String value) {
        return value.replaceAll("[\\s\\p{Punct}]", "").toLowerCase(Locale.ROOT);
    }
}
