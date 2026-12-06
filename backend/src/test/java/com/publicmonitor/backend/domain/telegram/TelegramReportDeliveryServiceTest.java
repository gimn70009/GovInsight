package com.publicmonitor.backend.domain.telegram;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;
import com.publicmonitor.backend.domain.monitoring.entity.*;
import com.publicmonitor.backend.domain.report.entity.MonitoringReport;
import com.publicmonitor.backend.domain.telegram.entity.*;
import com.publicmonitor.backend.domain.telegram.repository.TelegramDeliveryRepository;
import com.publicmonitor.backend.domain.telegram.service.*;
import com.publicmonitor.backend.domain.telegram.web.dto.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class TelegramReportDeliveryServiceTest {
    final TelegramDeliveryRepository repository = mock(TelegramDeliveryRepository.class);
    final TelegramSettingsService settings = mock(TelegramSettingsService.class);
    final TelegramClient client = mock(TelegramClient.class);
    final TelegramProperties properties = new TelegramProperties(true, "test-token", "123", Duration.ofSeconds(1), Duration.ofSeconds(1), "");
    final com.publicmonitor.backend.domain.report.service.ReportDeliveryContentService contentService = mock(com.publicmonitor.backend.domain.report.service.ReportDeliveryContentService.class);
    final TelegramDeliveryWorker worker = new TelegramDeliveryWorker(repository, settings, client, properties, Clock.systemUTC(), new com.publicmonitor.backend.domain.report.service.ReportDeliveryAttemptService(
            mock(com.publicmonitor.backend.domain.email.repository.EmailDeliveryRepository.class), repository, Clock.systemUTC()), contentService);
    TelegramDelivery target;
    @BeforeEach void setup() {
        when(contentService.getOrCreate(any())).thenReturn(new com.publicmonitor.backend.domain.email.EmailMessageContent("이메일과 동일한 본문", "<p>이메일과 동일한 본문</p>"));
        var report = MonitoringReport.pending(MonitoringRun.create(MonitoringTriggerType.MANUAL, 1, LocalDateTime.now()));
        report.complete("보고서", "저장된 본문", LocalDateTime.now());
        target = TelegramDelivery.pending(report, new TelegramRecipient("123", "원래 이름", true));
        when(repository.findForUpdate(1L)).thenReturn(Optional.of(target));
        when(settings.effective()).thenReturn(TelegramSettings.fromDefaults(properties));
        when(settings.validateTarget(any(), eq("123"))).thenReturn(new TelegramRecipient("123", "바뀐 이름", true));
    }
    @Test void 저장된_본문과_수신자_스냅샷을_사용한다() {
        when(client.sendPlainText(anyString(), anyString())).thenReturn(99L);
        worker.sendPending(1L);
        verify(client).sendPlainText("123", "이메일과 동일한 본문");
        assertThat(target.getStatus()).isEqualTo(TelegramDeliveryState.SENT);
        assertThat(target.getRecipientName()).isEqualTo("원래 이름");
        assertThat(target.getAttemptCount()).isEqualTo(1);
    }
    @Test void 같은_자동_전송_요청을_다시_받아도_보내지_않는다() {
        worker.sendPending(1L); worker.sendPending(1L);
        verify(client, times(1)).sendPlainText(anyString(), anyString());
    }
    @Test void 실패_시_개별_오류와_시도_횟수를_저장한다() {
        when(client.sendPlainText(anyString(), anyString())).thenThrow(new TelegramClientException("차단됨", null));
        worker.sendPending(1L);
        assertThat(target.getErrorMessage()).isEqualTo("차단됨");
        assertThat(target.getStatus()).isEqualTo(TelegramDeliveryState.FAILED);
        worker.sendPending(1L);
        verify(client, times(1)).sendPlainText(anyString(), anyString());
    }
    @Test void 실패_대상에게만_명시적으로_재전송한다() {
        target.begin(LocalDateTime.now()); target.fail("이전 실패");
        var result = worker.retry(1L, new TelegramRetryRequest("123", 1));
        assertThat(result.status()).isEqualTo(TelegramDeliveryState.SENT);
        assertThat(result.attemptCount()).isEqualTo(2);
    }
    @Test void 성공한_대상과_오래된_시도_횟수는_거절한다() {
        target.fail("실패");
        assertThatThrownBy(() -> worker.retry(1L, new TelegramRetryRequest("123", 5))).hasMessageContaining("이미 처리");
        target.complete(1L, LocalDateTime.now());
        assertThatThrownBy(() -> worker.retry(1L, new TelegramRetryRequest("123", 0))).hasMessageContaining("이미 처리");
        verifyNoInteractions(client);
    }
    @Test void 중지된_수신자에게_재전송하지_않는다() {
        target.fail("실패");
        when(settings.validateTarget(any(), eq("123"))).thenReturn(new TelegramRecipient("123", "팀", false));
        assertThatThrownBy(() -> worker.retry(1L, new TelegramRetryRequest("123", 0))).hasMessageContaining("수신 대상");
        verifyNoInteractions(client);
    }
    @Test void 전체_발송_중지와_다른_채팅_요청을_거절한다() {
        target.fail("실패");
        when(settings.effective()).thenReturn(TelegramSettings.fromDefaults(new TelegramProperties(false, "token", "123", Duration.ZERO, Duration.ZERO, "")));
        assertThatThrownBy(() -> worker.retry(1L, new TelegramRetryRequest("123", 0))).hasMessageContaining("꺼져");
        assertThatThrownBy(() -> worker.retry(1L, new TelegramRetryRequest("999", 0))).hasMessageContaining("이미 처리");
        verifyNoInteractions(client);
    }
    @Test void 한_수신자의_예외가_다른_수신자의_발송을_막지_않는다() {
        var preparation = mock(TelegramDeliveryPreparationService.class);
        var worker = mock(TelegramDeliveryWorker.class);
        when(preparation.prepare(7L)).thenReturn(List.of(1L, 2L, 3L));
        doThrow(new IllegalStateException("DB failure")).when(worker).sendPending(2L);
        try (var executor = Executors.newFixedThreadPool(3)) {
            new TelegramReportDeliveryService(preparation, worker, executor).deliver(7L);
        }
        verify(worker).sendPending(1L); verify(worker).sendPending(3L);
        verify(worker).recordUncertainFailure(2L);
    }
    @Test void 긴_보고서는_이메일_본문_전체를_순서대로_나눠_보낸다() {
        String body = "사업 설명: 지원 조건을 확인합니다. 😀\n".repeat(240);
        when(contentService.getOrCreate(any())).thenReturn(new com.publicmonitor.backend.domain.email.EmailMessageContent(body, "<p>동일 내용</p>"));
        when(client.sendPlainText(anyString(), anyString())).thenReturn(99L);
        worker.sendPending(1L);
        var messages = org.mockito.ArgumentCaptor.forClass(String.class);
        verify(client, atLeast(2)).sendPlainText(eq("123"), messages.capture());
        assertThat(String.join("", messages.getAllValues())).isEqualTo(body);
        assertThat(messages.getAllValues()).allSatisfy(text -> assertThat(text.length()).isLessThanOrEqualTo(4096));
        assertThat(target.getSentPartCount()).isEqualTo(messages.getAllValues().size());
        assertThat(target.getStatus()).isEqualTo(TelegramDeliveryState.SENT);
    }

    @Test void 일부_발송_실패시_명시적_재전송은_확인된_다음_메시지부터_보낸다() {
        String body = "가".repeat(4096) + "두 번째 메시지";
        when(contentService.getOrCreate(any())).thenReturn(new com.publicmonitor.backend.domain.email.EmailMessageContent(body, "<p>동일 내용</p>"));
        when(client.sendPlainText(eq("123"), anyString())).thenReturn(91L)
                .thenThrow(new TelegramClientException("접근 거부", 403)).thenReturn(92L);
        worker.sendPending(1L);
        assertThat(target.getStatus()).isEqualTo(TelegramDeliveryState.FAILED);
        assertThat(target.getSentPartCount()).isEqualTo(1);
        assertThat(target.getErrorMessage()).contains("1/2개 메시지 발송 완료");
        worker.retry(1L, new TelegramRetryRequest("123", 1));
        verify(client, times(1)).sendPlainText("123", "가".repeat(4096));
        verify(client, times(2)).sendPlainText("123", "두 번째 메시지");
        assertThat(target.getSentPartCount()).isEqualTo(2);
        assertThat(target.getStatus()).isEqualTo(TelegramDeliveryState.SENT);
        assertThat(target.getMessageId()).isEqualTo(92L);
    }

    @Test void 텔레그램에만_이모지를_붙이고_이메일_확정본은_유지한다() {
        String text = "공고 01 · 기회점수 80점 · 신규\n사업명: 공고\n종합 검토: 검토 의견\n공고 원문: https://example.org";
        var content = new com.publicmonitor.backend.domain.email.EmailMessageContent(text, "<p>원래 이메일</p>");
        when(contentService.getOrCreate(any())).thenReturn(content);
        when(client.sendPlainText(anyString(), anyString())).thenReturn(99L);
        worker.sendPending(1L);
        verify(client).sendPlainText(eq("123"), argThat(message -> message.contains("📌 공고 01")
                && message.contains("🔎 종합 검토: 검토 의견") && message.contains("🔗 공고 원문: https://example.org")));
        assertThat(content.plainText()).isEqualTo(text);
        assertThat(content.html()).isEqualTo("<p>원래 이메일</p>");
        assertThat(target.getFormatVersion()).isEqualTo(1);
    }

    @Test void 기존_부분_발송은_이모지를_추가하지_않고_기존_분할_기준으로_이어_보낸다() {
        String text = "공고 01 · 기회점수 80점 · 신규\n" + "제출기한: 확인 필요\n".repeat(500);
        when(contentService.getOrCreate(any())).thenReturn(new com.publicmonitor.backend.domain.email.EmailMessageContent(text, "<p>메일</p>"));
        var parts = com.publicmonitor.backend.domain.report.ReportTelegramTemplate.split(text);
        target.begin(LocalDateTime.now());
        target.partSent(90L);
        target.fail("이전 실패");
        when(client.sendPlainText(anyString(), anyString())).thenReturn(91L);
        worker.retry(1L, new TelegramRetryRequest("123", 1));
        var messages = org.mockito.ArgumentCaptor.forClass(String.class);
        verify(client, times(parts.size() - 1)).sendPlainText(eq("123"), messages.capture());
        assertThat(messages.getAllValues()).containsExactlyElementsOf(parts.subList(1, parts.size()));
        assertThat(target.getFormatVersion()).isZero();
        assertThat(target.getStatus()).isEqualTo(TelegramDeliveryState.SENT);
    }
}
