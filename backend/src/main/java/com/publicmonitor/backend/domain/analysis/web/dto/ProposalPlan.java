package com.publicmonitor.backend.domain.analysis.web.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.util.List;
import org.hibernate.validator.constraints.CodePointLength;

/** AI가 제안한 수행 방안. 공고에서 추출한 자격과 제출 의무는 기존 체크리스트에만 둔다. */
public record ProposalPlan(
        @CodePointLength(max = 240) String goal,
        @NotNull @Size(max = 3) List<@NotNull @Valid Point> steps,
        @CodePointLength(max = 200) String outcome,
        @NotNull @Size(max = 3) List<@NotNull @Valid Role> roles,
        @NotNull @Size(max = 3) List<@NotNull @Valid WritingPoint> writing,
        @NotNull @Size(max = 5) List<@NotNull @Valid Action> actions
) {
    public record Point(
            @NotBlank @CodePointLength(max = 60) String title,
            @NotBlank @CodePointLength(max = 240) String detail
    ) {}

    public record WritingPoint(
            @NotBlank @CodePointLength(max = 60) String title,
            @NotBlank @CodePointLength(max = 240) String detail,
            @CodePointLength(max = 150) String evaluationCriterion
    ) {}

    public record Role(
            @NotBlank @CodePointLength(max = 80) String participant,
            @NotBlank @CodePointLength(max = 200) String responsibility,
            @NotBlank @CodePointLength(max = 150) String discussion
    ) {}

    public record Action(
            @NotBlank @CodePointLength(max = 60) String title,
            @NotBlank @CodePointLength(max = 240) String detail,
            @NotBlank @CodePointLength(max = 60) String suggestedOwner,
            @NotBlank @CodePointLength(max = 120) String material,
            @CodePointLength(max = 180) String completionCriterion
    ) {}
}
