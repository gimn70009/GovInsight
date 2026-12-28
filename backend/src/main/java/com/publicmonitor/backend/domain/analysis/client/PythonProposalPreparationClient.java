package com.publicmonitor.backend.domain.analysis.client;

import com.publicmonitor.backend.domain.analysis.client.dto.PythonProposalPreparationRequest;
import com.publicmonitor.backend.domain.analysis.web.dto.AnalysisResultRequest;
import com.publicmonitor.backend.domain.document.exception.DocumentDetectionException;
import com.publicmonitor.backend.domain.document.exception.DocumentDetectionResponseCode;
import com.publicmonitor.backend.domain.monitoring.client.PythonMonitoringClientProperties;
import jakarta.validation.Validator;
import java.time.Duration;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

@Component
@org.springframework.context.annotation.Lazy
@Slf4j
public class PythonProposalPreparationClient {
    private final RestClient client;
    private final Validator validator;

    public PythonProposalPreparationClient(PythonMonitoringClientProperties properties, Validator validator) {
        this.validator = validator;
        var factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(properties.connectTimeout());
        factory.setReadTimeout(Duration.ofSeconds(260));
        client = RestClient.builder().baseUrl(properties.baseUrl()).requestFactory(factory).build();
    }

    public AnalysisResultRequest.Proposal generate(PythonProposalPreparationRequest request) {
        try {
            var response = client.post().uri("/internal/monitoring/proposal-prepare")
                    .body(request).retrieve().body(AnalysisResultRequest.Proposal.class);
            if (response != null && response.preparation() != null
                    && ("READY".equals(response.draftStatus()) || "STRATEGY_READY".equals(response.draftStatus()))
                    && validator.validate(response).isEmpty()) return response;
        } catch (RestClientException exception) {
            log.warn("사업 제안 선택 생성 실패. detectionId={} error={}",
                    request.document().detectionId(), exception.getClass().getSimpleName());
        }
        throw new DocumentDetectionException(DocumentDetectionResponseCode.PROPOSAL_PREPARATION_FAILED);
    }
}
