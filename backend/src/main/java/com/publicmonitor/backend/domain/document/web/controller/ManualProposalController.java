package com.publicmonitor.backend.domain.document.web.controller;

import com.publicmonitor.backend.domain.analysis.service.ManualProposalService;
import com.publicmonitor.backend.global.response.SuccessResponse;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.validation.constraints.Min;
import org.springframework.context.annotation.Lazy;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@Validated
public class ManualProposalController {
    private final ManualProposalService service;

    public ManualProposalController(@Lazy ManualProposalService service) {
        this.service = service;
    }

    @Operation(summary = "회사 적합도 40~59점 공고의 사업 제안 선택 생성")
    @PostMapping("/api/document-detections/{detectionId}/proposal-prepare")
    public SuccessResponse<Boolean> generate(@PathVariable @Min(1) Long detectionId) {
        return SuccessResponse.ok(service.generate(detectionId));
    }
}
