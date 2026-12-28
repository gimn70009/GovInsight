package com.publicmonitor.backend.domain.settings.service;

import static org.assertj.core.api.Assertions.*;

import com.publicmonitor.backend.domain.settings.exception.EvaluationSettingsException;
import com.publicmonitor.backend.domain.settings.repository.*;
import com.publicmonitor.backend.domain.settings.web.dto.*;
import com.publicmonitor.backend.domain.settings.web.dto.EvaluationSettingsData.*;
import com.publicmonitor.backend.global.config.JpaAuditingConfig;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.ObjectMapper;

@DataJpaTest(properties = {
    "spring.datasource.url=jdbc:h2:mem:evaluation-settings;MODE=Oracle;DB_CLOSE_DELAY=-1",
    "spring.datasource.driver-class-name=org.h2.Driver", "spring.datasource.username=sa", "spring.datasource.password=",
    "spring.jpa.hibernate.ddl-auto=create-drop", "spring.jpa.database-platform=org.hibernate.dialect.H2Dialect",
    "spring.jpa.show-sql=false", "app.local-admin.enabled=false", "app.monitoring.schedule.enabled=false"
})
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({JpaAuditingConfig.class, EvaluationSettingsService.class, AnalysisSettingsService.class,
        EvaluationSettingsIntegrationTest.MapperConfig.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class EvaluationSettingsIntegrationTest {
    @Autowired EvaluationSettingsService service;
    @Autowired AnalysisSettingsService analysis;
    @Autowired AnalysisSettingsRepository analysisSettings;
    @Autowired EvaluationSettingsRepository settings;
    @Autowired EvaluationSettingsRevisionRepository revisions;

    @TestConfiguration
    static class MapperConfig {
        @Bean ObjectMapper objectMapper() { return new ObjectMapper(); }
    }

    @BeforeEach void clear() { revisions.deleteAll(); settings.deleteAll(); analysisSettings.deleteAll(); }

    @Test void toggleIsIndependentOfCompanyRevisionAndRejectsStaleChanges() {
        assertThat(analysis.find()).isEqualTo(new AnalysisSettingsResponse(0, false));
        assertThat(analysisSettings.count()).isZero();
        assertThat(analysis.update(new UpdateAnalysisSettingsRequest(0L, true)))
                .isEqualTo(new AnalysisSettingsResponse(1, true));
        assertThat(analysis.find().reanalysisEnabled()).isTrue();
        assertThatThrownBy(() -> analysis.update(new UpdateAnalysisSettingsRequest(0L, false)))
                .isInstanceOf(EvaluationSettingsException.class);
        assertThat(analysis.update(new UpdateAnalysisSettingsRequest(1L, true)).revision()).isEqualTo(1);
        assertThat(analysis.update(new UpdateAnalysisSettingsRequest(1L, false)))
                .isEqualTo(new AnalysisSettingsResponse(2, false));
        assertThat(service.currentSnapshot().revision()).isZero();
        assertThat(revisions.count()).isZero();
    }

    @Test void defaultsApplyBeforeFirstSaveWithoutCreatingSettingsRecords() {
        assertThat(service.find().revision()).isZero();
        assertThat(service.currentSnapshot().revision()).isZero();
        assertThat(service.currentSnapshot().data()).isEqualTo(service.find().data());
        assertThat(service.revision(0)).isEqualTo(service.find().data());
        assertThat(settings.count()).isZero();
        assertThat(revisions.count()).isZero();
        assertThat(service.find().catalog().get("industries")).extracting(EvaluationSettingsResponse.SelectionGroup::name)
                .containsExactly("전자·첨단제조", "기계·모빌리티");
    }

    @Test void committedUpdatesRetainImmutableSnapshotsAndNoOpDoesNotBumpVersion() {
        var initial = service.find().data();
        var first = service.update(new UpdateEvaluationSettingsRequest(0L, initial));
        assertThat(first.revision()).isEqualTo(1);
        assertThat(first.updatedAt()).isNotNull();
        assertThat(service.currentSnapshot().data()).isEqualTo(initial);
        assertThat(service.update(new UpdateEvaluationSettingsRequest(1L, initial)).revision()).isEqualTo(1);
        var changed = withName(initial, "새 회사");
        assertThat(service.update(new UpdateEvaluationSettingsRequest(1L, changed)).revision()).isEqualTo(2);
        assertThat(service.revision(1)).isEqualTo(initial);
        assertThat(service.revision(2)).isEqualTo(changed);
        assertThat(service.revision(0)).isEqualTo(initial);
        assertThat(revisions.count()).isEqualTo(2);
        assertThat(service.find().data().company().name()).isEqualTo("새 회사");
    }

    @Test void expandedRolesAreOptInAndAllNineSurviveASnapshot() {
        var initial = service.find().data();
        var c = initial.criteria();
        var roles = service.find().catalog().get("roles").stream()
                .flatMap(group -> group.options().stream()).toList();
        assertThat(roles).hasSize(9).contains("지원사업 수혜기업", "사업화 추진기업", "기술 수요조사 제안기업");
        assertThat(c.roles()).doesNotContain("지원사업 수혜기업", "사업화 추진기업", "기술 수요조사 제안기업");
        var custom = new EvaluationSettingsData(initial.company(), new Criteria(c.industries(), c.tasks(),
                roles, c.businessTypes(), c.goals(), c.preparationDays(), c.participationMode(), c.urgencyDays(), c.preset()));
        service.update(new UpdateEvaluationSettingsRequest(0L, custom));
        assertThat(service.currentSnapshot().data().criteria().roles()).isEqualTo(roles);
        assertThat(service.revision(0)).isEqualTo(initial);
    }

    @Test void customPreparationDaysSurviveSaveReloadAndSnapshot() {
        var initial = service.find().data();
        var c = initial.criteria();
        var custom = new EvaluationSettingsData(initial.company(), new Criteria(c.industries(), c.tasks(),
                c.roles(), c.businessTypes(), c.goals(), 18, c.participationMode(), c.urgencyDays(), c.preset()));
        var saved = service.update(new UpdateEvaluationSettingsRequest(0L, custom));
        assertThat(service.find().data().criteria().preparationDays()).isEqualTo(18);
        assertThat(service.currentSnapshot().data().criteria().preparationDays()).isEqualTo(18);
        var unset = new EvaluationSettingsData(initial.company(), new Criteria(c.industries(), c.tasks(),
                c.roles(), c.businessTypes(), c.goals(), null, c.participationMode(), c.urgencyDays(), c.preset()));
        service.update(new UpdateEvaluationSettingsRequest(saved.revision(), unset));
        assertThat(service.find().data().criteria().preparationDays()).isNull();
        assertThat(service.revision(saved.revision()).criteria().preparationDays()).isEqualTo(18);
    }

    @Test void customUrgencyDaysSurviveSaveReloadAndHistoricalSnapshot() {
        var initial = service.find().data();
        var c = initial.criteria();
        var custom = new EvaluationSettingsData(initial.company(), new Criteria(c.industries(), c.tasks(),
                c.roles(), c.businessTypes(), c.goals(), c.preparationDays(), c.participationMode(), 10, c.preset()));
        var saved = service.update(new UpdateEvaluationSettingsRequest(0L, custom));
        assertThat(service.find().data().criteria().urgencyDays()).isEqualTo(10);
        assertThat(service.currentSnapshot().data().criteria().urgencyDays()).isEqualTo(10);
        service.update(new UpdateEvaluationSettingsRequest(saved.revision(), initial));
        assertThat(service.revision(saved.revision()).criteria().urgencyDays()).isEqualTo(10);
    }

    @Test void staleEditorCannotOverwriteSavedConfiguration() {
        var initial = service.find().data();
        service.update(new UpdateEvaluationSettingsRequest(0L, initial));
        service.update(new UpdateEvaluationSettingsRequest(1L, withName(initial, "먼저 저장한 회사")));
        assertThatThrownBy(() -> service.update(new UpdateEvaluationSettingsRequest(1L, withName(initial, "오래된 화면"))))
                .isInstanceOf(EvaluationSettingsException.class);
        assertThat(service.find().data().company().name()).isEqualTo("먼저 저장한 회사");
        assertThat(revisions.count()).isEqualTo(2);
    }

    @Test void unknownAndDuplicateSelectionsAreRejectedWithoutSaving() {
        var initial = service.find().data();
        var c = initial.company();
        for (var industries : List.of(List.of("없는 분야"), List.of("반도체", "반도체"))) {
            var invalid = new EvaluationSettingsData(new Company(c.name(), c.type(), c.location(), c.establishedOn(),
                    c.description(), industries, c.technologies(), c.projects(), c.certifications()), initial.criteria());
            assertThatThrownBy(() -> service.update(new UpdateEvaluationSettingsRequest(0L, invalid)))
                    .isInstanceOf(EvaluationSettingsException.class);
        }
        assertThat(settings.count()).isZero();
    }

    @Test void unknownHistoricalRevisionIsNotSilentlyScoredWithCurrentSettings() {
        assertThat(service.revision(0)).isEqualTo(service.find().data());
        assertThatThrownBy(() -> service.revision(99)).isInstanceOf(EvaluationSettingsException.class);
    }

    private EvaluationSettingsData withName(EvaluationSettingsData data, String name) {
        var c = data.company();
        return new EvaluationSettingsData(new Company(name, c.type(), c.location(), c.establishedOn(), c.description(),
                c.industries(), c.technologies(), c.projects(), c.certifications()), data.criteria());
    }
}
