package com.publicmonitor.backend.domain.report.service;

import com.publicmonitor.backend.domain.email.EmailMessageContent;
import com.publicmonitor.backend.domain.email.service.EmailReportContentService;
import com.publicmonitor.backend.domain.report.entity.MonitoringReportStatus;
import com.publicmonitor.backend.domain.report.repository.MonitoringReportRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.context.annotation.Lazy;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** Commit one immutable rendering before either channel starts sending it. */
@Lazy @Service @RequiredArgsConstructor
public class ReportDeliveryContentService {
    private final MonitoringReportRepository reports;
    private final EmailReportContentService builder;

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public EmailMessageContent getOrCreate(Long reportId) {
        var report = reports.findForTelegramById(reportId).orElseThrow();
        if (report.getStatus() != MonitoringReportStatus.COMPLETED)
            throw new IllegalStateException("완료된 보고서만 발송할 수 있습니다.");
        if (report.getDeliveryText() == null) {
            var content = builder.build(report);
            report.freezeDeliveryContent(content.plainText(), content.html());
            reports.flush();
        }
        return new EmailMessageContent(report.getDeliveryText(), report.getDeliveryHtml());
    }
}
