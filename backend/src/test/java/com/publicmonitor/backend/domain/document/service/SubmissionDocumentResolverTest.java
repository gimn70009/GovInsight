package com.publicmonitor.backend.domain.document.service;

import static org.assertj.core.api.Assertions.assertThat;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.Preparation;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;

class SubmissionDocumentResolverTest {
    @Test
    void pdf_쪽을_넘어가는_제출방법_표는_비고와_서류명을_구분한다() {
        String header = "제출 서류\t제출방법\t양식\t비고\n";
        for (String continuation : List.of(header, "", "※ 별도 안내를 확인합니다.\n")) {
            String original = "아. 신청서식 및 제출서류\n◦ 제출서류\n" + header
                    + "1. 연구계획서\t전자서식,\t붙임2\t(공통) PDF 제출\n일반서식\n"
                    + "2. 장비 예산 심의\t요청서\t일반서식\t붙임3\t(해당) 장비 1억 원\n이상 과제\n"
                    + "(공통) 주관/공동기관\n3. 신청자격 적정성\t확인서 및\t- ‘적정성 확인서’\n"
                    + "증빙서류\t전자서식\t-\t입력 시 첨부\n※ 필수 증빙자료: 납세증명서,\n회계감사보고서 또는 재무제표\n"
                    + "(해당) 주관기관\n4. 가점 확인서 및 증빙서류\t전자서식\t-\t- 증빙서류는 ‘가점 확인서’\n입력 시 첨부\n"
                    + "5. 개인정보 및 과세정보\n제공 동의서,\t일반서식\t붙임4\t(공통) 참여자\n보안서약서\n"
                    + "- 25 -\n\n" + continuation
                    + "6. 사업자등록증 사본\t-\t-\t(해당) 영리기관\n"
                    + "7. 중견기업 확인서\t-\t-\t(해당) 중견기업\n"
                    + "2. 평가 및 선정 절차\n1. 평가서\t일반서식\t붙임5\t(공통) 평가위원";
            var rows = SubmissionDocumentResolver.resolve(null, List.of(attachment("공고.pdf", original)), null).documents();
            assertThat(rows).extracting(SubmissionDocument::title).containsExactly("연구계획서", "장비 예산 심의 요청서",
                    "신청자격 적정성 확인서 및 증빙서류", "가점 확인서 및 증빙서류",
                    "개인정보 및 과세정보 제공 동의서, 보안서약서", "사업자등록증 사본", "중견기업 확인서");
            assertThat(rows).allSatisfy(row -> {
                assertThat(original).contains(row.source().excerpt());
                assertThat(row.stage()).isEqualTo("APPLICATION");
            });
            assertThat(rows.get(0).conditions()).contains("전자서식, 일반서식", "붙임2");
            assertThat(rows.get(1).conditions()).contains("(해당) 장비 1억 원 이상 과제");
            assertThat(rows.get(2).conditions()).contains("(공통) 주관/공동기관")
                    .anySatisfy(value -> assertThat(value).contains("납세증명서", "회계감사보고서 또는 재무제표"));
            assertThat(rows.get(3).requirementLevel()).isEqualTo("CONDITIONAL");
            assertThat(rows.get(3).conditions()).contains("(해당) 주관기관");
            assertThat(rows.get(5).source().excerpt()).startsWith("6.");
        }
    }

    @Test
    void 비교표의_같은_제출서류를_두번_붙이거나_전체_필수로_만들지_않는다() {
        String text = "<채용 비교표>\n구 분\t의무채용\t추가채용\n"
                + "제출서류\t가입증명서\t가입증명서\n채용확인서\t채용확인서\n"
                + "□ 신청서류\n제출 서류\t제출방법\t양식\t비고\n"
                + "1. 사업계획서\t일반서식\t붙임2\t(공통) 신청자\n※ 채용확인서는 협약시 제출";
        var rows = SubmissionDocumentResolver.resolve(null, List.of(attachment("공고.pdf", text)), null).documents();
        assertThat(rows).extracting(SubmissionDocument::title).containsExactly("사업계획서", "가입증명서", "채용확인서");
        assertThat(rows.get(1).appliesTo()).contains("의무채용", "추가채용");
        assertThat(rows.get(1).requirementLevel()).isEqualTo("CONDITIONAL");
        assertThat(rows.get(2).stage()).isEqualTo("AGREEMENT");
    }

    @Test
    void 요약의_증빙서류_묶음과_저장된_분류명은_상세표의_두_실제서류로_대체한다() throws IOException {
        String original = fixture("category-reference");
        Preparation preparation = new ObjectMapper().readValue("""
                {"submissionDocuments":[
                  {"title":"증빙서류","requirementLevel":"MANDATORY","stage":"APPLICATION",
                   "source":{"origin":"ATTACHMENT","attachmentName":"공고.hwpx","excerpt":"③·④증빙서류 각 1부"}},
                  {"title":"증빙서류","requirementLevel":"CONDITIONAL","stage":"APPLICATION",
                   "source":{"origin":"ATTACHMENT","attachmentName":"공고.hwpx","excerpt":"③·④증빙서류 각 1부"}}
                ]}
                """, Preparation.class);
        for (Preparation saved : java.util.Arrays.asList(null, preparation)) {
            var guide = SubmissionDocumentResolver.resolve(null, List.of(attachment("공고.hwpx", original)), saved);
            assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly(
                    "제출 공문", "사업계획서", "(증빙서류) 개인정보 이용동의서", "(증빙서류) 기업신용평가등급 확인서");
            assertThat(guide.documents().getLast().requirementLevel()).isEqualTo("CONDITIONAL");
            assertThat(guide.documents().getLast().conditions()).anySatisfy(value -> assertThat(value).contains("민간기관"));
            assertThat(guide.documents().getLast().source().excerpt()).contains("④ (증빙서류)");
            var output = java.nio.file.Path.of("build/submission-category-guide.json");
            java.nio.file.Files.createDirectories(output.getParent());
            java.nio.file.Files.writeString(output, new ObjectMapper().writeValueAsString(guide), StandardCharsets.UTF_8);
        }
    }

    @Test
    void 독립_증빙자료와_다른_출처_단계_미해결_번호는_묶음명으로_삭제하지_않는다() throws IOException {
        String original = fixture("category-reference");
        String generic = "④ 증빙서류 각 1부";
        var independent = SubmissionDocumentResolver.resolve(original.replace("[/표]",
                "필수\t⑤ 증빙서류\t기타 사업실적 자료\t신청 시\n[/표]"), List.of(), null);
        assertThat(independent.documents()).anySatisfy(item -> {
            assertThat(item.title()).isEqualTo("증빙서류");
            assertThat(item.source().location()).isEqualTo("표의 6행");
        });
        var otherSource = SubmissionDocumentResolver.resolve("신청서류\n" + generic,
                List.of(attachment("공고.hwpx", original)), null);
        assertThat(otherSource.documents()).anySatisfy(item -> {
            assertThat(item.title()).isEqualTo("증빙서류 각 1부");
            assertThat(item.source().origin()).isEqualTo("NOTICE_BODY");
        });
        var otherStage = SubmissionDocumentResolver.resolve(original + "\n□ 협약 절차\n협약 시 제출서류\n" + generic, List.of(), null);
        assertThat(otherStage.documents()).anySatisfy(item -> {
            assertThat(item.title()).isEqualTo("증빙서류 각 1부");
            assertThat(item.stage()).isEqualTo("AGREEMENT");
        });
        var unresolved = SubmissionDocumentResolver.resolve(original.replace("③·④증빙서류", "③·⑥증빙서류"), List.of(), null);
        assertThat(unresolved.documents()).anySatisfy(item -> assertThat(item.title()).isEqualTo("증빙서류 각 1부"));
        var specific = SubmissionDocumentResolver.resolve("신청서류\n① 기타 실적 증빙서류 각 1부", List.of(), null);
        assertThat(specific.documents()).singleElement().satisfies(item -> assertThat(item.title()).contains("기타 실적 증빙서류"));
    }

    @Test
    void 일반목록과_두가지_표에서_문의처를_제외하고_공통_제출조건을_보존한다() {
        String condition = "모든 제출서류는 PDF로 제출하며, 마감일 이후에는 보완 불가";
        String raw = "* " + condition + " \uFFFD 문의처: 서류 제출 지원센터";
        for (String prefix : List.of(
                "신청서류\n① 사업계획서\n",
                "신청서류\n[표]\n제출서류\t비고\n사업계획서\t필수\n[/표]\n",
                "신청서류\n제출 서류\n주요내용\n비고\n필수\n사업계획서\n사업 수행계획 작성\n")) {
            var guide = SubmissionDocumentResolver.resolve(prefix + raw, List.of(), null);
            assertThat(guide.documents()).hasSize(1);
            assertThat(guide.notes()).singleElement().satisfies(note -> {
                assertThat(note.text()).isEqualTo(condition + ".");
                assertThat(note.appliesTo()).isNull();
                assertThat(note.source().excerpt()).contains(raw);
            });
            assertThat(guide.documents().getFirst().requirementLevel()).isEqualTo("MANDATORY");
        }
    }


    @Test
    void 유의사항에_붙은_문의절은_표시에서_분리하고_원문근거는_그대로_보존한다() throws IOException {
        String condition = "제출서류 등에 누락·착오가 있더라도 신청마감일 이후 수정·보완·교체 등 일체 불가";
        String raw = "* " + condition + " \uF06F 신청·접수 시스템(K-Startup) 문의 :국번없이 1357 (시스템운영팀)";
        var guide = SubmissionDocumentResolver.resolve("신청서류\n① 사업계획서\n" + raw, List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly("사업계획서");
        assertThat(guide.notes()).singleElement().satisfies(note -> {
            assertThat(note.text()).isEqualTo(condition + ".");
            assertThat(note.appliesTo()).isNull();
            assertThat(note.source().excerpt()).isEqualTo("신청서류\n" + raw);
        });
        var output = java.nio.file.Path.of("build/submission-note-checks/contact-boundary-guide.json");
        java.nio.file.Files.createDirectories(output.getParent());
        java.nio.file.Files.writeString(output, new ObjectMapper().writeValueAsString(guide), StandardCharsets.UTF_8);
    }


    @Test
    void CBAM_제출표의_11개_서류와_유형별_대상_및_공통_조건을_보존한다() throws IOException {
        var guide = SubmissionDocumentResolver.resolve(null, List.of(attachment("공고.hwpx", fixture("cbam"))), null);
        assertThat(guide.documents()).hasSize(11);
        assertThat(guide.documents()).allSatisfy(item -> {
            assertThat(item.stage()).isEqualTo("APPLICATION");
            assertThat(item.source().origin()).isEqualTo("ATTACHMENT");
            assertThat(item.source().attachmentName()).isEqualTo("공고.hwpx");
        });
        assertThat(guide.documents().get(3).title()).contains("EU 수출실적 증빙양식");
        assertThat(guide.documents().get(3).requirementLevel()).isEqualTo("CONDITIONAL");
        assertThat(guide.documents().getFirst().appliesTo()).isEqualTo("유형1 · 유형2");
        var financial = guide.documents().getLast();
        assertThat(financial.title()).contains("최근 3년간 표준재무제표증명원", "‘23", "’24", "2025");
        assertThat(financial.requirementLevel()).isEqualTo("CONDITIONAL");
        assertThat(financial.appliesTo()).isEqualTo("유형1");
        assertThat(financial.conditions()).anySatisfy(condition -> assertThat(condition).contains("유형2: 제출 대상 아님"));
        assertThat(financial.source().excerpt()).contains("유형1 | 유형2", "○\nX");
        assertThat(guide.notes()).singleElement().satisfies(note -> assertThat(note.text()).contains("1개월 이내", "마감일 기준"));
    }

    @Test
    void 포상_서류_다섯개와_파일형식_날인_안내를_보존하고_중복_목록을_합친다() throws IOException {
        String original = fixture("award");
        var guide = SubmissionDocumentResolver.resolve(original + "\n□ 제출서류\n◦ (서식1) “포상 신청서” 1부\n◦ (서식2) “공적조서” 1부\n□ 서류 작성 유의사항", List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly(
                "포상 신청서 1부", "공적조서 1부", "포상에 대한 동의 및 확인서 1부",
                "사업자 등록증 및 법인등기부등본 각 1부", "기타 공적을 인정할 수 있는 증빙서류 각 1부");
        assertThat(guide.documents()).allSatisfy(item -> assertThat(item.stage()).isEqualTo("APPLICATION"));
        assertThat(guide.notes()).anySatisfy(note -> assertThat(note.text()).contains("PDF 및 HWP"));
        assertThat(guide.notes()).anySatisfy(note -> assertThat(note.text()).contains("직인 날인"));
    }

    @Test
    void 같은_서류라도_신청_협약_단계와_대상이_다르면_구별한다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n① 사업계획서\n협약 시 제출서류\n① 사업계획서\n② 확약서(선정 기업에 한함)", List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::stage).containsExactly("APPLICATION", "AGREEMENT", "AGREEMENT");
        assertThat(guide.documents().getLast().requirementLevel()).isEqualTo("CONDITIONAL");
        assertThat(guide.documents().getLast().appliesTo()).contains("선정 기업에 한함");
    }

    @Test
    void 줄바꿈_조건과_선택_서류_및_면제_주석을_보존한다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n① 확인서\n해당 기업만 제출\n② 추천서(선택)\n③ 사업자등록증\n* 개인기업은 사업자등록증 제출 면제\n□ 평가 방법", List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::requirementLevel).containsExactly("CONDITIONAL", "OPTIONAL", "CONDITIONAL");
        assertThat(guide.documents().getFirst().conditions()).anySatisfy(condition -> assertThat(condition).contains("해당 기업만"));
        assertThat(guide.notes()).singleElement().satisfies(note -> assertThat(note.text()).contains("개인기업"));
    }

    @Test
    void 불완전한_대상_행이나_전원_제외_행을_필수로_표시하지_않는다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n유형1 유형2\n① 신청서\n○ X\n② 동의서\n○\n③ 확인서\nX X", List.of(), null);
        assertThat(guide.documents()).singleElement().satisfies(item -> {
            assertThat(item.title()).isEqualTo("신청서");
            assertThat(item.appliesTo()).isEqualTo("유형1");
        });
    }

    @Test
    void 서류명만_있는_첨부나_작성예시를_제출_의무로_추정하지_않는다() {
        var guide = SubmissionDocumentResolver.resolve("첨부 목록\n신청서\n작성 예시\n제출서류\n사업계획서", List.of(
                attachment("신청서.hwpx", "제출서류\n사업계획서"),
                attachment("참고자료.pdf", "제출서류\n동의서"),
                attachment("신청안내.pdf", "첨부 목록\n사업계획서")), null);
        assertThat(guide.documents()).isEmpty();
    }

    @Test
    void 생략_또는_다른_파일_경계에서_잘린_표는_확정하지_않는다() {
        for (String boundary : List.of("[일부 원문 생략]", "[파일: 다음.hwpx]", "x".repeat(200_000))) {
            var guide = SubmissionDocumentResolver.resolve("신청서류\n사업계획서\n" + boundary, List.of(), null);
            assertThat(guide.documents()).isEmpty();
        }
    }

    @Test
    void 파싱_실패_첨부는_읽지_않으며_본문만으로도_제출목록을_제공한다() {
        var failed = DocumentAttachment.create(null, "실패공고.pdf", "https://example.org", "pdf", "application/pdf", 1L, "hash", "제출서류\n동의서", AttachmentParseStatus.FAILED, null);
        var guide = SubmissionDocumentResolver.resolve("제출서류\n① 신청서", List.of(failed), null);
        assertThat(guide.documents()).singleElement().satisfies(item -> {
            assertThat(item.title()).isEqualTo("신청서");
            assertThat(item.source().origin()).isEqualTo("NOTICE_BODY");
            assertThat(item.stage()).isNull();
        });
    }

    @Test
    void 저장된_근거_서류를_보완하되_원문의_유형_조건과_후속_단계를_유지한다() {
        Preparation preparation = new ObjectMapper().readValue("""
                {"submissionDocuments":[
                  {"title":"재무제표","requirementLevel":"MANDATORY","stage":"APPLICATION","source":{"origin":"NOTICE_BODY","excerpt":"재무제표 제출"}},
                  {"title":"보증서","requirementLevel":"CONDITIONAL","stage":"AGREEMENT","source":{"origin":"NOTICE_BODY","excerpt":"협약 시 보증서 제출"}},
                  {"title":"동의서","requirementLevel":"RECOMMENDED","source":{"origin":"AI_RECOMMENDATION","excerpt":"추천"}},
                  {"title":"추천서","source":{"origin":null,"excerpt":"추천"}},
                  {"title":"추천서","source":{"origin":"NOTICE_BODY","excerpt":" "}}
                ]}
                """, Preparation.class);
        var guide = SubmissionDocumentResolver.resolve("신청서류\n유형1\n유형2\n① 재무제표\n○\nX\n□ 유의사항\n협약 시 보증서 제출", List.of(), preparation);
        assertThat(guide.documents()).hasSize(2);
        assertThat(guide.documents().getFirst().requirementLevel()).isEqualTo("CONDITIONAL");
        assertThat(guide.documents().getLast().stage()).isEqualTo("AGREEMENT");
    }

    @Test
    void 목록_뒤의_작성예시는_앞의_유효한_서류를_지우거나_예시_서류를_추가하지_않는다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n① 사업계획서\n작성 예시\n신청서류\n① 동의서", List.of(), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly("사업계획서");
    }

    @Test
    void 공통_선택_또는_조건부_안내가_있으면_필수로_표시하지_않는다() {
        for (String note : List.of("모든 서류는 해당 기업만 제출", "전체 서류는 선택 제출")) {
            var guide = SubmissionDocumentResolver.resolve("신청서류\n① 사업계획서\n※ " + note, List.of(), null);
            assertThat(guide.documents()).singleElement().satisfies(item -> assertThat(item.requirementLevel())
                    .isEqualTo(note.contains("선택") ? "OPTIONAL" : "CONDITIONAL"));
            assertThat(guide.notes()).singleElement().satisfies(item -> assertThat(item.text()).contains(note));
        }
    }

    @Test
    void 클린제조환경_원문의_빈_가점서류를_공통_유의사항으로_표시하지_않는다() throws IOException {
        var guide = SubmissionDocumentResolver.resolve(null, List.of(attachment("클린제조환경_공고.hwpx", fixture("clean"))), null);
        // Keep the resolver output available for the offline browser check of this real notice.
        var output = java.nio.file.Path.of("build/submission-note-checks/clean-guide.json");
        java.nio.file.Files.createDirectories(output.getParent());
        java.nio.file.Files.writeString(output, new ObjectMapper().writeValueAsString(guide), StandardCharsets.UTF_8);
        assertThat(guide.notes()).noneSatisfy(note -> assertThat(note.text()).contains("제출서류 없음"));
        assertThat(guide.notes()).anySatisfy(note -> {
            assertThat(note.appliesTo()).isEqualTo("중소기업(소상공인) 확인서");
            assertThat(note.text()).isEqualTo("신청일 기준으로 유효한 서류여야 합니다. ‘소상공인’임이 명시되어 있어야 합니다.");
            assertThat(note.source().excerpt()).contains("□ 중소기업(소상공인) 확인서", "* 신청일 기준 기간유효 必, 소상공인 명시 必");
        });
        assertThat(guide.notes()).anySatisfy(note -> {
            assertThat(note.text()).contains("제공을 요구하지 않은 경우", "7~11번", "동의한 경우에는 제출하지 않습니다");
            assertThat(note.appliesTo()).isNull();
        });
        assertThat(guide.notes()).anySatisfy(note -> {
            assertThat(note.text()).isEqualTo("가점 항목마다 필요한 서류가 다릅니다. 8쪽의 가점 항목을 확인해 주세요.");
            assertThat(note.source().excerpt()).contains("8p 가점항목 참고");
        });
    }

    @Test
    void 같은_발급조건도_적용서류가_다르면_대상을_보존한다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n① 사업자등록증명원\n* 신청일로부터 1개월 이내 발급분\n② 납세증명서\n* 신청일로부터 1개월 이내 발급분", List.of(), null);
        assertThat(guide.notes()).hasSize(2);
        assertThat(guide.notes()).extracting(note -> note.appliesTo()).containsExactly("사업자등록증명원", "납세증명서");
        assertThat(guide.notes()).allSatisfy(note -> {
            assertThat(note.text()).isEqualTo("신청일로부터 1개월 이내에 발급된 서류여야 합니다.");
            assertThat(note.source().excerpt()).contains(note.appliesTo(), "* 신청일로부터 1개월 이내 발급분");
        });
    }

    @Test
    void 연결할_서류가_없거나_관련없는_주석을_공통조건으로_승격하지_않는다() {
        var guide = SubmissionDocumentResolver.resolve("제출서류\n* 신청일 기준 기간유효 必\n(제출서류 없음)\n① 사업계획서\n* 선정규모는 50개사\n* 문의전화 1234\n2\n* 신청일 기준 기간유효 必", List.of(), null);
        assertThat(guide.notes()).isEmpty();
    }

    @Test
    void 공통조건과_특정기업_면제조건은_원문_대상과_예외를_유지한다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n① 사업자등록증\n② 동의서\n* 개인기업은 사업자등록증 제출 면제\n* 모든 서류는 마감일 기준 유효한 경우만 인정", List.of(), null);
        assertThat(guide.notes()).hasSize(2);
        assertThat(guide.notes().getFirst().appliesTo()).isEqualTo("사업자등록증");
        assertThat(guide.notes().getFirst().text()).contains("개인기업", "제출 면제");
        assertThat(guide.notes().getLast().appliesTo()).isNull();
        assertThat(guide.notes().getLast().text()).contains("모든 서류", "마감일 기준", "유효한 경우만");
    }

    @Test
    void 숫자_문장부호가_다른_조건을_중복으로_합치지_않는다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n① 확인서\n* 유효기간 1.5개월\n* 유효기간 15개월\n* 유효기간 1.5개월", List.of(), null);
        assertThat(guide.notes()).extracting(note -> note.text()).containsExactly("유효기간 1.5개월.", "유효기간 15개월.");
    }

    @Test
    void 유형별_조건은_대상과_원문_표식을_함께_보존한다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n유형1 유형2\n① 확인서\n○ X\n* 신청일 기준 기간유효 必", List.of(), null);
        assertThat(guide.notes()).singleElement().satisfies(note -> {
            assertThat(note.appliesTo()).isEqualTo("확인서 · 유형1");
            assertThat(note.source().excerpt()).contains("유형1 | 유형2", "○ X", "* 신청일 기준 기간유효 必");
        });
    }

    @Test
    void 별도_주어가_있는_조건을_직전_서류에_연결하지_않는다() {
        var guide = SubmissionDocumentResolver.resolve("제출서류\n① 사업계획서\n* 풍수해보험 보험기간이 신청마감일 기준 유효한 경우 인정", List.of(), null);
        assertThat(guide.notes()).isEmpty();
    }

    @Test
    void 아래_목록_조건을_앞선_서류에_소급_적용하지_않는다() {
        var guide = SubmissionDocumentResolver.resolve("제출서류\n① 사업계획서\n※ 아래 추가 서류 제출은 해당 기업만 제출", List.of(), null);
        assertThat(guide.documents()).singleElement().satisfies(item -> assertThat(item.requirementLevel()).isEqualTo("MANDATORY"));
        assertThat(guide.notes()).singleElement().satisfies(item -> assertThat(item.text()).contains("해당 기업만"));
    }

    @Test
    void 초격차_원문표의_서류_5개와_설명_형식_민간기관_조건을_구별한다() throws IOException {
        var guide = SubmissionDocumentResolver.resolve(null, List.of(attachment("초격차_공고.hwpx", fixture("startup"))), null);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly(
                "제출 공문", "사업계획서", "증빙자료", "발표자료", "기업신용평가등급 확인서");
        assertThat(guide.documents()).extracting(SubmissionDocument::requirementLevel).containsExactly(
                "MANDATORY", "MANDATORY", "MANDATORY", "MANDATORY", "CONDITIONAL");
        assertThat(guide.documents()).allSatisfy(item -> {
            assertThat(item.stage()).isEqualTo("APPLICATION");
            assertThat(item.documentNames()).containsExactly(item.title());
            assertThat(item.source().excerpt()).doesNotContain("평가 및 선정절차");
        });
        assertThat(guide.documents().get(1).conditions()).isEmpty();
        assertThat(guide.documents().get(2).detail()).isEqualTo("사업계획에 기재한 내용을 증빙하는 자료를 준비해 주세요.");
        assertThat(guide.documents().get(3).formats()).containsExactly("PDF");
        assertThat(guide.documents().get(3).conditions()).singleElement().asString().contains("제출하지 않은 기관", "사업계획서로 발표");
        assertThat(guide.documents().getLast().conditions()).containsExactly("제출 대상: 민간기관");
        assertThat(guide.documents().getLast().detail()).contains("신청·접수 기간 안에 평가받은");
        assertThat(guide.documents().getLast().source().excerpt()).contains("해당시", "신청‧접수기간 내 평가된 확인서", "민간기관");
        var output = java.nio.file.Path.of("build/submission-document-checks/startup-guide.json");
        java.nio.file.Files.createDirectories(output.getParent());
        java.nio.file.Files.writeString(output, new ObjectMapper().writeValueAsString(guide), StandardCharsets.UTF_8);
    }

    @Test
    void 명시한_여러_서류만_이름을_나누고_복합명과_수량은_보존한다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n① 사업자등록증 및 법인등기부등본 각 1부\n② 운영·지원 사업계획서\n③ 사업계획서 또는 제안서", List.of(), null);
        assertThat(guide.documents().getFirst().documentNames()).containsExactly("사업자등록증", "법인등기부등본");
        assertThat(guide.documents().getFirst().detail()).contains("각 1부");
        assertThat(guide.documents().get(1).documentNames()).containsExactly("운영·지원 사업계획서");
        assertThat(guide.documents().getLast().documentNames()).containsExactly("사업계획서", "제안서");
        assertThat(guide.documents().getLast().conditions()).anySatisfy(value -> assertThat(value).contains("선택 조건"));
    }

    @Test
    void 표_내용을_잘못_서류로_저장했거나_인용이_없는_후보를_보완하지_않는다() throws IOException {
        var preparation = new ObjectMapper().readValue("""
                {"submissionDocuments":[
                  {"title":"운영·지원 사업계획서","stage":"APPLICATION","source":{"origin":"NOTICE_BODY","excerpt":"사업계획서\\n운영·지원 사업계획서"}},
                  {"title":"신청‧접수기간 내 평가된 확인서","stage":"APPLICATION","source":{"origin":"NOTICE_BODY","excerpt":"기업신용평가등급 확인서\\n신청‧접수기간 내 평가된 확인서\\n민간기관"}},
                  {"title":"동의서","source":{"origin":"NOTICE_BODY","excerpt":"동의서 필수 제출"}}
                ]}
                """, Preparation.class);
        var guide = SubmissionDocumentResolver.resolve(fixture("startup"), List.of(), preparation);
        assertThat(guide.documents()).hasSize(5);
    }

    @Test
    void 조건부_표의_적용대상이_없으면_추정하지_않는다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n주요내용\n비고\n해당시\n확인서\n자격 확인", List.of(), null);
        assertThat(guide.documents()).singleElement().satisfies(item -> {
            assertThat(item.requirementLevel()).isEqualTo("CONDITIONAL");
            assertThat(item.appliesTo()).isNull();
            assertThat(item.conditions()).singleElement().asString().contains("구체적인 적용 대상은 원문을 확인");
        });
    }

    @Test
    void 묶음_서류의_다른_수량을_하나로_축약하지_않는다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n사업계획서 1부 및 제안서 2부", List.of(), null);
        assertThat(guide.documents()).singleElement().satisfies(item -> {
            assertThat(item.documentNames()).containsExactly("사업계획서", "제안서");
            assertThat(item.detail()).contains("사업계획서 1부", "제안서 2부");
        });
    }

    @Test
    void 일반_서류명에_포함되더라도_원문의_특정기간_의무는_보완한다() {
        var preparation = new ObjectMapper().readValue("""
                {"submissionDocuments":[{"title":"2025년 재무제표","stage":"APPLICATION", "requirementLevel":"MANDATORY",
                  "source":{"origin":"NOTICE_BODY","excerpt":"2025년 재무제표 제출"}}]}
                """, Preparation.class);
        var guide = SubmissionDocumentResolver.resolve("신청서류\n재무제표\n□ 유의사항\n2025년 재무제표 제출", List.of(), preparation);
        assertThat(guide.documents()).extracting(SubmissionDocument::title).containsExactly("재무제표", "2025년 재무제표");
    }

    @Test
    void 내용표_뒤_공통_제출_예외를_필수_표식보다_우선한다() {
        var guide = SubmissionDocumentResolver.resolve("신청서류\n주요내용\n비고\n필수\n사업계획서\n운영 계획\n발표자료\n발표 내용\n* 모든 서류는 해당 기업만 제출", List.of(), null);
        assertThat(guide.documents()).hasSize(2).allSatisfy(item -> {
            assertThat(item.requirementLevel()).isEqualTo("CONDITIONAL");
            assertThat(item.conditions()).contains("모든 서류는 해당 기업만 제출.");
            assertThat(item.source().excerpt()).contains("모든 서류는 해당 기업만 제출");
        });
        assertThat(guide.notes()).singleElement().satisfies(note -> assertThat(note.text()).contains("모든 서류"));
    }

    @Test
    void 변환본_한_쪽에서만_일치한_제출표에_쪽수와_행을_함께_표시한다() {
        String table = "신청서류\n[표]\n제출서류\t비고\n사업계획서\t필수\n[/표]";
        String first = "[PDF 3페이지 시각 판독]\n사업 개요\n\n[PDF 5페이지 시각 판독]\n";
        String local = "\n\n[문서 전체 텍스트 추출]\n" + table;
        var guide = SubmissionDocumentResolver.resolve(null, List.of(attachment("공고.hwpx", first + table + local)), null);
        assertThat(guide.documents()).singleElement().satisfies(doc -> {
            assertThat(doc.source().location()).isEqualTo("변환본 5쪽 · 표의 2행");
            assertThat(doc.source().excerpt()).isEqualTo("사업계획서\t필수");
        });
        for (String text : List.of(first + "사업 기간" + local, first.replace("사업 개요", table) + table + local)) {
            var ambiguous = SubmissionDocumentResolver.resolve(null, List.of(attachment("공고.hwpx", text)), null);
            assertThat(ambiguous.documents()).isNotEmpty().allSatisfy(doc ->
                    assertThat(doc.source().location()).isEqualTo("표의 2행"));
        }
    }

    @Test
    void pdf_빈_쪽과_중복_판독을_보존하고_원본_쪽수와_표의_행을_연결한다() {
        String table = "신청서류\n[표]\n제출서류\t비고\n사업계획서\t필수\n[/표]";
        var file = attachment("공고.pdf", table).recordPageTexts("""
                {"converted":false,"pages":[["서문"],[""],["사업 계획서 필수","사업계획서\\t필수"]]}
                """);
        var guide = SubmissionDocumentResolver.resolve(null, List.of(file), null);
        assertThat(guide.documents()).singleElement().satisfies(doc -> {
            assertThat(doc.source().location()).isEqualTo("3쪽 · 표의 2행");
            assertThat(doc.source().excerpt()).isEqualTo("사업계획서\t필수");
        });
    }

    @Test
    void 한글_판독_대상이_아닌_쪽도_고유한_서류명으로_찾고_같은_이름이_여러_쪽이면_생략한다() {
        String title = "인재채움뱅크 운영기관 신청서";
        String nativeText = "제출서류\n[표]\n제출서류\t비고\n" + title + "\t필수\n[/표]";
        var file = attachment("공고.hwpx", nativeText);
        String index = """
                {"converted":true,"pages":[["표지"],["공고 개요"],["필수 인재채움뱅크\\n운영 기관 신청서"]]}
                """;
        file.recordPageTexts(index);
        var guide = SubmissionDocumentResolver.resolve(null, List.of(file), null);
        assertThat(guide.documents()).singleElement().satisfies(doc ->
                assertThat(doc.source().location()).isEqualTo("변환본 3쪽 · 표의 2행"));
        for (String invalid : List.of(index.replace("표지", title), index.replace("표지", title + " 필수")
                .replace("공고 개요", title + " 필수"), "{", "{\"pages\":[null]}")) {
            file.recordPageTexts(invalid);
            assertThat(SubmissionDocumentResolver.resolve(null, List.of(file), null).documents())
                    .singleElement().satisfies(doc -> assertThat(doc.source().location()).isEqualTo("표의 2행"));
        }
    }

    private static String fixture(String name) throws IOException {
        try (var stream = SubmissionDocumentResolverTest.class.getResourceAsStream("/submission-documents/" + name + ".txt")) {
            return new String(stream.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    private static DocumentAttachment attachment(String name, String text) {
        return DocumentAttachment.create(null, name, "https://example.org/notice", "hwpx", "application/zip", 1L, "hash", text, AttachmentParseStatus.COMPLETED, null);
    }
}
