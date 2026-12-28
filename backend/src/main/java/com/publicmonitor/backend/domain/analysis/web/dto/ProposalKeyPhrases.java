package com.publicmonitor.backend.domain.analysis.web.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.util.List;
import org.hibernate.validator.constraints.CodePointLength;

/** 사업 제안 본문에서 선택한 표시용 문구. 기존 제안에는 이 항목이 없다. */
public record ProposalKeyPhrases(
        @Size(max = 4) List<@NotBlank @CodePointLength(min = 3, max = 40) String> strategy,
        @Size(max = 5) List<@NotBlank @CodePointLength(min = 3, max = 40) String> idea,
        @Size(max = 3) List<@NotBlank @CodePointLength(min = 3, max = 40) String> roles,
        @Size(max = 7) List<@NotBlank @CodePointLength(min = 3, max = 40) String> materials,
        @Size(max = 5) List<@NotBlank @CodePointLength(min = 3, max = 40) String> actions,
        @Size(max = 3) List<@NotBlank @CodePointLength(min = 3, max = 40) String> agenda,
        @Size(max = 4) List<@NotBlank @CodePointLength(min = 3, max = 40) String> stops
) {}
