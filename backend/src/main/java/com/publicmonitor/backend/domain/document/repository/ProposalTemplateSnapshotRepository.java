package com.publicmonitor.backend.domain.document.repository;

import com.publicmonitor.backend.domain.document.entity.ProposalTemplateSnapshot;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ProposalTemplateSnapshotRepository extends JpaRepository<ProposalTemplateSnapshot, String> {}
