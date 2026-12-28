package com.publicmonitor.backend.domain.document.service;

import static org.assertj.core.api.Assertions.assertThat;

import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.util.List;
import org.junit.jupiter.api.Test;

class SubmissionRecoveryTest {
    private List<SubmissionDocument> read(String text) {
        return SubmissionDocumentResolver.resolve(text, List.of(), null).documents();
    }

    @Test void mergedHeaderSeparatesRecipientFromObligationAndKeepsWrappedNames() {
        var docs = read("""
                □ 제출서류
                [표]
                순번\t부속서류명\t필수여부\t필수여부\t파일 ⏎ 형식\t비고
                01\t연구소 인증서\t필수\t과제별 1개\thwp\t원본
                02\t감사보고서 또는 재무제표 ⏎ (최근3개년)\t필수\t주관/공동기관별\tpdf\t비영리기관 면제
                03\t자가점검표\t선택\t주관기관\tpdf\t서명 필요
                [/표]
                """);
        assertThat(docs).extracting(SubmissionDocument::title)
                .containsExactly("연구소 인증서", "감사보고서 또는 재무제표 (최근3개년)", "자가점검표");
        assertThat(docs).extracting(SubmissionDocument::requirementLevel)
                .containsExactly("MANDATORY", "CONDITIONAL", "OPTIONAL");
        assertThat(docs.get(0).appliesTo()).isEqualTo("과제별 1개");
        assertThat(docs.get(1).conditions()).anyMatch(c -> c.contains("비영리기관 면제"));
        assertThat(docs.get(1).source().excerpt()).contains("⏎");
    }

    @Test void separateRoleFlagsPreserveRequiredConditionalAndExcludedRoles() {
        var docs = read("""
                □ 제출서류
                [표]
                번호\t제출 서류\t제출 여부\t제출 여부\t비고
                번호\t제출 서류\t주관\t참여\t비고
                1\t중복지원 검토표 1부\t필수\t필수\t서식1
                2\t협약서\t필수\t-\t서식2
                3\t사용인감계 1부\t해당 시\t해당 시\t서식3
                4\t확인서\t해당 시 필수\t해당 시 필수\t서식4
                [/표]
                """);
        assertThat(docs).extracting(SubmissionDocument::requirementLevel)
                .containsExactly("MANDATORY", "MANDATORY", "CONDITIONAL", "CONDITIONAL");
        assertThat(docs.get(1).appliesTo()).isEqualTo("주관");
        assertThat(docs.getFirst().appliesTo()).isEqualTo("주관 · 참여");
    }

    @Test void alternateRepresentationsDeduplicateOnlyWithinSameAudience() {
        String text = """
                신청서 접수 및 제출서류
                [표]
                구분\t제출서류
                참여대학\tㅇ 홈페이지 온라인 접수 ⏎ ① 신청공문 ② 대학 고유번호증 ⏎ ③ 운영규정 ⏎ ㅇ 접수마감 ⏎ 2027.1.2.
                연수업체 ⏎ (국내)\t① 신청공문 ② 사업자등록증 ⏎ ㅇ 접수마감
                연수업체 ⏎ (글로벌)\t① 신청서(계획서 포함) 1부
                [/표]
                """;
        String repeated = text;
        for (int i = 0; i < 3; i++) repeated = repeated.replace(String.valueOf((char) ('①' + i)), Character.toString(0xF02B1 + i));
        var docs = read(text + repeated);
        assertThat(docs).extracting(SubmissionDocument::title)
                .containsExactly("신청공문", "대학 고유번호증", "운영규정", "신청공문", "사업자등록증", "신청서(계획서 포함)");
        assertThat(docs.get(3).appliesTo()).isEqualTo("연수업체 (국내)");
        assertThat(docs).allSatisfy(doc -> assertThat(text).contains(doc.source().excerpt()));
        assertThat(read(repeated)).hasSize(6);
    }

    @Test void bindingAndMediaAreIndependentRowsAcrossPageBreaks() {
        var docs = read("""
                ㅇ (제출 서류)
                ① 지정 신청서 1부(원본)
                ② 사업계획서 제본 7부(원본)
                * 표지에 표시하여 제출
                ③ 기관 증명서 일체 1부
                ④ 기타 증빙자료 일체 1부
                4
                * 모든 서류는 A4용지 크기로 제출
                ⑤ 제출서류 USB 1개
                """);
        assertThat(docs).extracting(SubmissionDocument::title).containsExactly("지정 신청서 1부(원본)",
                "사업계획서 제본 7부(원본)", "기관 증명서 일체 1부", "기타 증빙자료 일체 1부", "제출서류 USB 1개");
        assertThat(read("□ 신청서류\nㅇ 서약서 1부\nㅇ 법인설립허가증(또는 사업자등록증 등) 1부")).hasSize(2);
    }

    @Test void bonusEvidenceDoesNotInheritCommonObligation() {
        var docs = read("""
                □ 제출서류
                ◦ (공통 제출서류) 모든 서류를 제출해야 함(필수)
                [표]
                번호\t제출서류\t비고
                1\t신청서\t도입기업
                [/표]
                ◦ 선택 제출서류: 신청 과제유형 및 우대사항 확인 후 해당서류 제출
                우대사항
                [표]
                항목\t점수
                기술기업\t2
                [/표]
                ◦ 가점을 받고자 하는 경우 아래의 우대사항 증빙서류를 반드시 제출
                제출서류
                ① 기술기업 확인서
                ② 추천서
                """);
        assertThat(docs).extracting(SubmissionDocument::requirementLevel)
                .containsExactly("MANDATORY", "CONDITIONAL", "CONDITIONAL");
        assertThat(docs.getLast().conditions()).anyMatch(c -> c.contains("가점"));
    }

    @Test void roundAndTrackKeepTheirOwnEvidenceAndFlatBodyStopsAtNextField() {
        var docs = read("가. Track 1 연구\nㅇ (사전심사 제출물) 연구계획서\nㅇ (본선 제출물) ➊보고서(내용, 결과), ➋코드\n"
                + "나. Track 2 개발\nㅇ (사전심사 제출물) 사전제안서");
        assertThat(docs).extracting(SubmissionDocument::title)
                .containsExactly("연구계획서", "보고서(내용, 결과)", "코드", "사전제안서");
        assertThat(docs.getLast().appliesTo()).contains("Track 2");
        assertThat(docs.get(1).requirementLevel()).isEqualTo("CONDITIONAL");
        assertThat(read("수요조사 ㅇ (제출서류) 가 신청서 1부(붙임 참조) ㅇ (제출방법) 온라인 제출"))
                .extracting(SubmissionDocument::title).containsExactly("가 신청서 1부(붙임 참조)");
    }
}
