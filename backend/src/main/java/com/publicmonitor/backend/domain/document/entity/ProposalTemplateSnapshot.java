package com.publicmonitor.backend.domain.document.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Entity
@Getter
@Table(name = "proposal_template_snapshots")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ProposalTemplateSnapshot {
    @Id
    @Column(name = "input_hash", length = 64)
    private String inputHash;

    @Column(name = "outline_json", nullable = false, columnDefinition = "CLOB")
    private String outlineJson;

    public ProposalTemplateSnapshot(String inputHash, String outlineJson) {
        this.inputHash = inputHash;
        this.outlineJson = outlineJson;
    }
}
