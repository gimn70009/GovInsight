package com.publicmonitor.backend.domain.telegram.service;
import com.publicmonitor.backend.domain.report.entity.MonitoringReportStatus;
import com.publicmonitor.backend.domain.report.ReportTelegramTemplate;
import com.publicmonitor.backend.domain.report.service.ReportDeliveryContentService;
import com.publicmonitor.backend.domain.telegram.*;
import com.publicmonitor.backend.domain.telegram.entity.*;
import com.publicmonitor.backend.domain.telegram.exception.*;
import com.publicmonitor.backend.domain.telegram.repository.TelegramDeliveryRepository;
import com.publicmonitor.backend.domain.telegram.web.dto.*;
import java.time.*;
import lombok.RequiredArgsConstructor;
import org.springframework.context.annotation.Lazy;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.*;

import com.publicmonitor.backend.domain.report.service.ReportDeliveryAttemptService;
@Lazy @Service @RequiredArgsConstructor
public class TelegramDeliveryWorker {
    private final TelegramDeliveryRepository deliveries;
    private final TelegramSettingsService settingsService;
    private final TelegramClient client;
    private final TelegramProperties properties;
    private final Clock clock;
    private final ReportDeliveryAttemptService attempts;
    private final ReportDeliveryContentService contentService;
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void sendPending(Long id) {
        if (!attempts.claimTelegram(id)) return;
        var d = locked(id);
        if (d.getStatus() != TelegramDeliveryState.PENDING) return;
        attempt(d, false);
    }
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public TelegramRecipientDeliveryResponse retry(Long id, TelegramRetryRequest request) {
        var d = locked(id);
        if (d.getStatus() != TelegramDeliveryState.FAILED || d.getAttemptCount() != request.expectedAttemptCount()
                || !d.getChatId().equals(request.expectedChatId())
                || d.getReport().getStatus() != MonitoringReportStatus.COMPLETED)
            throw new TelegramException(TelegramResponseCode.REPORT_CHANGED);
        var settings = settingsService.effective();
        if (!settings.isEnabled()) throw new TelegramException(TelegramResponseCode.DISABLED);
        if (!settingsService.validateTarget(settings, request.expectedChatId()).isEnabled())
            throw new TelegramException(TelegramResponseCode.RECIPIENT_CHANGED);
        attempt(d, true);
        return TelegramRecipientDeliveryResponse.from(d);
    }
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void recordUncertainFailure(Long id) {
        var d = locked(id);
        if (d.getStatus() == TelegramDeliveryState.PENDING) {
            if (d.getAttemptCount() == 0) d.begin(now());
            d.fail("발송 결과를 저장하지 못했습니다. 채팅에서 수신 여부를 확인해 주세요.");
        }
    }
    private TelegramDelivery locked(Long id) {
        return deliveries.findForUpdate(id).orElseThrow(() -> new TelegramException(TelegramResponseCode.REPORT_NOT_FOUND));
    }
    private void attempt(TelegramDelivery d, boolean begin) {
        if (begin) d.begin(now());
        if (properties.botToken().isBlank()) { d.fail("서버의 봇 토큰을 확인해 주세요."); return; }
        var report = d.getReport();
        d.prepareFormatting();
        var messages = ReportTelegramTemplate.render(contentService.getOrCreate(report.getId()).plainText(), d.getFormatVersion());
        int firstPart = d.getSentPartCount();
        try {
            for (int part = firstPart; part < messages.size(); part++) {
                if (part > firstPart) Thread.sleep(1100);
                d.partSent(client.sendPlainText(d.getChatId(), messages.get(part)));
            }
            d.complete(d.getMessageId(), now());
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            d.fail("발송이 중단됐습니다. 수신 여부를 확인한 뒤 재전송해 주세요.");
        } catch (TelegramClientException e) {
            String progress = d.getSentPartCount() == 0 ? "" : d.getSentPartCount() + "/" + messages.size() + "개 메시지 발송 완료. ";
            d.fail(progress + e.getMessage());
        }
    }
    private LocalDateTime now() { return LocalDateTime.now(clock.withZone(ZoneId.of("Asia/Seoul"))); }
}
