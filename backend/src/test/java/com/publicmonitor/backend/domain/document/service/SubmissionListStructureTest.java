package com.publicmonitor.backend.domain.document.service;

import static org.assertj.core.api.Assertions.assertThat;

import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

class SubmissionListStructureTest {
    @Test
    void regionalNoticeKeepsConditionalDocumentsAndOriginalEvidence() {
        String source = """
                □ 제출서류
                1) 사업신청 공문 1부
                2) 사업제안서, 기본계획서, 주요내용, 예산운용계획서 ([붙임4] 공모신청 서식 참고), 발표자료(ppt) 각 13부
                * 대표 고용노동(지)청에 원본 1부, 노동부 본부(산재예방지원과)에 사본 12부 제출
                3) 운영기관이 있는 경우 단체소개서, 유사사업 추진실적(실적 있는 경우에 한함)
                4) 운영기관을 선정한 경우 지방정부와 운영기관과의 책임과 역할이 포함된 내부협약서, 운영기관 실체 확인 증빙서류(단체등록증, 법인등기부 등본, 사업자등록증 사본 등) 각 1부
                * 지방정부-운영기관 내부협약서는 최종 선정 통보일 기준 30일 이내 제출 가능
                유의
                □ 유의사항
                1) 다른 확인서
                """;
        // The converted page and the full extraction differ by a heading fragment and marker spacing.
        String complete = source + source.replace("유의\n", "").replaceAll("([1-4]\\)) ", "$1");
        var docs = SubmissionDocumentResolver.resolve(complete, List.of(), null).documents();
        assertThat(docs).extracting(SubmissionDocument::requirementLevel)
                .containsExactly("MANDATORY", "MANDATORY", "CONDITIONAL", "CONDITIONAL");
        assertThat(docs.get(2).title()).isEqualTo("단체소개서, 유사사업 추진실적(실적 있는 경우에 한함)");
        assertThat(docs.get(2).conditions()).containsExactly("운영기관이 있는 경우에 제출합니다.");
        assertThat(docs.get(3).title()).contains("내부협약서", "증빙서류").endsWith("각 1부");
        assertThat(docs.get(3).conditions()).containsExactly("운영기관을 선정한 경우에 제출합니다.");
        assertThat(docs).allSatisfy(d -> assertThat(complete).contains(d.source().excerpt()));
    }

    @ParameterizedTest
    @ValueSource(strings = {"·", "•", "○", "◦", "●", "-", "▪", "ㆍ", "ㅇ"})
    void bulletListsResumeAfterAnInterveningNotice(String point) {
        String source = point + " 제출서류\n" + point + " 단체소개서\n□ 유의사항\n※ 모든 서류는 서명 후 제출\n"
                + point + " 유사사업 추진실적(실적 있는 경우에 한함)\n" + point + " 내부협약서\n"
                + "□ 유의사항\n□ 문의처\n" + point + " 별개 신청서";
        var guide = SubmissionDocumentResolver.resolve(source, List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title)
                .containsExactly("단체소개서", "유사사업 추진실적(실적 있는 경우에 한함)", "내부협약서");
        assertThat(guide.documents()).allSatisfy(d -> assertThat(d.source().excerpt()).doesNotContain("유의사항", "서명"));
        assertThat(guide.notes()).anySatisfy(n -> assertThat(n.text()).contains("서명"));
    }

    @Test
    void firstUnrecognizedItemDoesNotHideTheNextNumberOrMakeProseMandatory() {
        var guide = SubmissionDocumentResolver.resolve("제출서류\n1) 시스템에서 입력합니다.\n2) 신청서\n3) 단체소개서", List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly("신청서", "단체소개서");
    }

    @Test
    void consecutiveNumbersBridgeNotesAndUnrecognizedItemsButNeverRestartedSections() {
        String source = "제출서류\n1) 신청서\n※ 유의사항\n서명 후 제출합니다.\n2) 정관\n"
                + "3) 온라인에서 별도 확인합니다.\n4) 협약서\n□ 유의사항\n1) 다른 신청서";
        var docs = SubmissionDocumentResolver.resolve(source, List.of(), null).documents();
        assertThat(docs).extracting(SubmissionDocument::title).containsExactly("신청서", "정관", "협약서");
        assertThat(docs).allSatisfy(d -> assertThat(d.source().excerpt()).doesNotContain("온라인", "서명"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"제출서류(별지서식 참조)", "ㅇ 구비 자료 [붙임 2 참고]", "3. 신청 서류 (첨부 양식 참조)"})
    void referenceAnnotationsDoNotHideTheFollowingList(String heading) {
        var guide = SubmissionDocumentResolver.resolve(heading + "\n1) 참여신청서\n2) 운영계획서", List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly("참여신청서", "운영계획서");
    }

    @Test
    void nestedListsKeepNamedDeliverablesAndSeparateInlineFormReferences() {
        String source = """
                4. 신청 방법
                ㅇ 제출서류(별지서식 참조)
                - ① 운영기관 지정 신청서 * 관련 시행규칙 별지 제7호서식
                - ② 첨부서류
                (1) 정관 또는 이에 준하는 약정
                (2) 시설 운영계획서
                (3) 인력 및 시설 현황과 증명서류 등
                (4) 확약서
                ㅇ 제출 방식
                - 기관장 명의의 공문 제출
                ㅇ 제출 기간 : 2028. 3. 1. ~ 2028. 3. 15.
                5. 평가 기준
                ① 전문 인력 보유
                """;
        var guide = SubmissionDocumentResolver.resolve(source, List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly(
                "운영기관 지정 신청서", "정관 또는 이에 준하는 약정", "시설 운영계획서", "인력 및 시설 현황과 증명서류 등", "확약서");
        assertThat(guide.documents().getFirst().detail()).contains("별지 제7호서식");
        assertThat(guide.documents()).allSatisfy(d -> {
            assertThat(source).contains(d.source().excerpt());
            assertThat(d.source().excerpt()).doesNotContain("제출 방식", "제출 기간", "평가 기준");
        });
        assertThat(SubmissionNotesProjection.input(source, List.of(), guide).request().documents()).hasSize(5);
    }

    @ParameterizedTest
    @ValueSource(strings = {"(1)", "1)", "1.", "①", "가."})
    void nominalDeliverablesAreRecognizedOnlyInsideTheSubmissionList(String marker) {
        String items = marker + " 참여자 명부\n" + marker + " 수행실적 목록\n" + marker + " 단체 규약";
        var guide = SubmissionDocumentResolver.resolve("구비서류\n" + items, List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly("참여자 명부", "수행실적 목록", "단체 규약");
        assertThat(SubmissionDocumentResolver.resolve("평가 기준\n" + items, List.of(), null).documents()).isEmpty();
    }

    @Test
    void annotationsDoNotEraseConditionalAndAlternativeRequirements() {
        var guide = SubmissionDocumentResolver.resolve("제출서류\n(1) 실적증명서 ※ 해당 기관만 제출\n(2) 정관 또는 규약", List.of(), null);
        assertThat(guide.documents()).hasSize(2);
        assertThat(guide.documents().getFirst().requirementLevel()).isEqualTo("CONDITIONAL");
        assertThat(guide.documents().getFirst().conditions()).anySatisfy(c -> assertThat(c).contains("해당 기관만"));
        assertThat(guide.documents().getLast().title()).isEqualTo("정관 또는 규약");
    }

    @ParameterizedTest
    @ValueSource(strings = {"ㅇ 제출 방법", "□ 접수 기간", "3. 선정 절차", "(2) 지원 자격", "○ 제출 장소"})
    void nextSectionDoesNotBecomeTheLastDocumentDetails(String boundary) {
        var guide = SubmissionDocumentResolver.resolve("제출서류\n(1) 신청서\n(2) 확약서\n" + boundary + "\n1) 별개 확인서", List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly("신청서", "확약서");
        assertThat(guide.documents()).allSatisfy(d -> assertThat(d.source().excerpt()).doesNotContain("별개", boundary));
    }

    @Test
    void explanatoryProseAndReferenceOnlySectionsDoNotBecomeDocuments() {
        for (String source : List.of("제출서류는 별도 안내합니다.\n(1) 신청서",
                "참고 자료\n제출서류(양식 참조)\n(1) 신청서", "제출서류(별지 참조, 법인만)\n(1) 신청서", "제출서류(양식 참조)\n(1) 시스템에서 신청합니다.\n(2) 인력을 갖출 것")) {
            assertThat(SubmissionDocumentResolver.resolve(source, List.of(), null).documents()).isEmpty();
        }
    }
    @Test
    void conditionalGroupAppliesOnlyToItsChildren() {
        String source = "제출서류\n① 신청서\n② 첨부서류(법인에 해당하는 경우)\n(1) 정관\n(2) 등기부등본\n③ 확약서";
        var guide = SubmissionDocumentResolver.resolve(source, List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly("신청서", "정관", "등기부등본", "확약서");
        assertThat(guide.documents()).extracting(SubmissionDocument::requirementLevel).containsExactly("MANDATORY", "CONDITIONAL", "CONDITIONAL", "MANDATORY");
        for (int i : List.of(1, 2)) {
            assertThat(guide.documents().get(i).conditions()).anySatisfy(c -> assertThat(c).contains("법인"));
            assertThat(source).contains(guide.documents().get(i).source().excerpt());
            assertThat(guide.documents().get(i).source().excerpt()).contains("법인에 해당하는 경우");
        }
    }

}
