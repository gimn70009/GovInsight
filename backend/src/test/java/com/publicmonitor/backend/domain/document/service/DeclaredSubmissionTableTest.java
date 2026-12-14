package com.publicmonitor.backend.domain.document.service;

import static org.assertj.core.api.Assertions.assertThat;
import java.util.List;
import org.junit.jupiter.api.Test;

class DeclaredSubmissionTableTest {
    private static final String TEXT = """
            ※ 지원 제외 사유에 해당하는 경우 신청서 제출 불가
            □ 신청 제출서류
            ◦ 공통 제출서류: 아래 모든 서류를 제출
            [표]
            구분	제출 서류	비 고
            1	추진계획서 1부 ⏎ - 견적서 및 비교 견적서 ⏎ - 상세 사양서(자유양식)	주관·협력기업
            2	사업자등록증명원, 법인등기부등본 각(최근 2개월 이내) 1부	주관·협력기업
            3	최근 3년간 재무제표 각 1부 ⏎ - 보유 연도가 부족한 경우 해당 연도분만 제출 ⏎ - 결산 실적이 없는 경우 세금 증명서로 대체	주관기업
            4	공정 현장동영상 자료(3분 이내)	주관기업
            5	기타 서류(참여확인서, 동의서, 부담금 납부확약서)	주관 또는 ⏎ 협력기업
            [/표]
            ◦ 선택 제출서류: 신청 내용에 따라 해당 서류 제출
            [표]
            구분	세부내용	증빙자료
            신규 구축	새로 구축하는 경우	∙ 개발 산출 내역 ⏎ (계획서 내)
            설비 개선	기존 설비를 개선하는 경우	∙ 구매증빙, 감가상각신고서, ⏎ 제조일자 확인 사진 등 ⏎ (자유양식)
            [/표]
            """;

    @Test void 번호행과_하위서류_대체조건_비문서형자료를_누락하지_않는다() {
        var docs = SubmissionDocumentResolver.resolve(TEXT, List.of(), null).documents();
        assertThat(docs).hasSize(7);
        assertThat(docs.subList(0, 5)).allSatisfy(item -> assertThat(item.requirementLevel()).isEqualTo("MANDATORY"));
        assertThat(docs.getFirst().detail()).contains("견적서", "상세 사양서");
        assertThat(docs.get(2).conditions()).anyMatch(value -> value.contains("대체"));
        assertThat(docs.get(3).title()).contains("동영상");
        assertThat(docs.get(4).appliesTo()).isEqualTo("주관 또는 협력기업");
        assertThat(docs.subList(5, 7)).allSatisfy(item -> {
            assertThat(item.requirementLevel()).isEqualTo("CONDITIONAL");
            assertThat(item.conditions()).anyMatch(value -> value.contains("경우"));
        });
        assertThat(docs.get(6).title()).contains("구매증빙", "제조일자 확인 사진");
        assertThat(docs).allSatisfy(item -> assertThat(TEXT).contains(item.source().excerpt()));
    }

    @Test void 다른_단계와_표_각주를_보존하고_작성예시와_잘린표를_확정하지_않는다() {
        String text = "협약 제출서류\n[표]\n번호\t제출서류\t비고\n1\t동영상 자료\t주관기업\n[/표]\n* 모든 제출서류는 서명 필수\n";
        var docs = SubmissionDocumentResolver.resolve(text, List.of(), null).documents();
        assertThat(docs).hasSize(1);
        assertThat(docs.getFirst().stage()).isEqualTo("AGREEMENT");
        assertThat(docs.getFirst().conditions()).anyMatch(value -> value.contains("서명"));
        assertThat(SubmissionDocumentResolver.resolve("작성 예시\n" + text, List.of(), null).documents()).isEmpty();
        assertThat(SubmissionDocumentResolver.resolve(text.replace("[/표]", ""), List.of(), null).documents()).isEmpty();
    }

    @Test void 과제유형과_우대가_함께_있는_안내를_가점전용으로_바꾸지_않는다() {
        String text = "□ 제출서류\n◦ 선택 제출서류: 신청 과제유형 및 우대사항 확인 후 해당서류 제출\n"
                + "[표]\n구분\t세부내용\t증빙자료\n신규 도입\t신규 도입하는 경우\t구매증빙 사진\n[/표]\n";
        var item = SubmissionDocumentResolver.resolve(text, List.of(), null).documents().getFirst();
        assertThat(item.appliesTo()).isEqualTo("신규 도입");
        assertThat(item.conditions()).noneMatch(value -> value.contains("가점을 신청"));
    }

    @Test void 한글번호_제출목록과_확인서외_지정증_요약서_대조표도_읽는다() {
        String text = "다. 제출서류\n① 제안서 전자파일: 제안서 1식\n② 지정증\n③ 계획서 5부 및 요약서(3매 이내) 5부\n④ 모델 대조표(지정양식)\n라. 제출 방법\n온라인 제출\n";
        var docs = SubmissionDocumentResolver.resolve(text, List.of(), null).documents();
        assertThat(docs).hasSize(4);
        assertThat(docs.get(2).title()).contains("요약서", "5부");
        assertThat(docs.getLast().title()).contains("대조표");
    }

    @Test void 파일구분_선택은_선택서류가_아니며_다음_절의_설명을_서류에_붙이지_않는다() {
        String text = "□ 제출서류\n① (공동신청일 경우) 협정서\n파일구분 선택 후 온라인 제출\n"
                + "② 기관 사업실적 1부\n4 심사 및 선정\n" + "평가 설명\n".repeat(200);
        var docs = SubmissionDocumentResolver.resolve(text, List.of(), null).documents();
        assertThat(docs).hasSize(2);
        assertThat(docs.getFirst().requirementLevel()).isEqualTo("CONDITIONAL");
        assertThat(docs.getLast().source().excerpt()).doesNotContain("평가 설명");
    }
}
