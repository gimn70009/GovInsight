import json
from datetime import date

from app.domains.analysis.context.evaluation_settings import EvaluationSettingsSnapshot
from app.domains.analysis.schemas.feasibility import FeasibilityEvidence
from app.domains.analysis.schemas.result import (
    Eligibility,
    OpportunityAssessment,
    OpportunityDimensionType,
)
from app.domains.analysis.workflow.application_schedule import ApplicationSchedule
from app.domains.analysis.workflow.deadlines import (
    has_early_closure_warning,
    primary_period,
    resolve_application_deadline,
    short_application_period,
)
from app.domains.analysis.workflow.feasibility_scoring import (
    SCORING_POLICY_VERSION,
    score_feasibility,
)
from app.domains.analysis.workflow.opportunity_scoring import OPPORTUNITY_SCORING_RUBRIC

CONFIGURED_RUBRIC = """
사용자 설정 기회 점수 산정표:
- 사용자 선호는 회사 보유 사실이 아닙니다. 선택 항목의 개수나 반복에 가점하지 않습니다.
- opportunity의 industry, task, role, business_type, goal은 각각 industries, tasks, roles,
  businessTypes, goals에서 가장 강한 일치 항목 하나를 selected에 그대로 씁니다.
  status는 직접 DIRECT, 인접·간접 RELATED, 근거 없음 NONE, 역할 불명 UNKNOWN입니다.
  quote에는 수행자·수혜자·행동이 드러나는 연속 원문을, focus에는 그 안의 핵심 명사구를
  복사합니다. 없으면 빈 문자열입니다. 제목·회사 정보·이전 분석을 근거로 쓰지 않습니다.
  검색 후보 외 별첨 품목표·기술 정의도 확인합니다. 대상 산업표에서 제외·예시를 빼고
  한 산업만 정확히 겹쳐도 DIRECT입니다. 권역과 세부 분야가 함께 보이게 인용합니다.
  다른 분야의 자격을 합치지 않습니다. 한 신청 역할에서 과업·유형·성과를 판단합니다.
  참여기업 표기만으로 공급·도입·연구기관 역할을 인정하지 않습니다. 파트너 확보는 별도입니다.
  표 머리글을 각 행에 적용합니다. 과업 예시와 별도 선정이 필요한 연계 혜택은 RELATED입니다.
  운영기관이 수혜기업에 제공하는 지원은 제외합니다. 인력 배치는 채용 지원이 아닙니다.
  운영 인건비 지원은 인력·채용 RELATED이며 전문인력 확보와 구별합니다.
  공급사의 납품과 타 기관의 컨설팅을 구분합니다. 전문 구축의 일부 기능은 RELATED입니다.
  공급사 등록은 자격에서 확인합니다. 기술 교육에는 명확한 기술 주제가 필요합니다.
  설비 도입과 제품화·실증은 구분합니다. 행사·홍보·교류만 있으면 promotion_only=true입니다.
- 근거 문장은 실제로 일치하는 조건과 불일치·확인 필요 항목을 설명합니다. 산식·내부 필드명·점수
나열은 쓰지 않습니다.
- 접수 상태는 긍정문으로 한 번만 설명합니다. 다른 단계의 기한·예외는 유지합니다.
  법령이 붙은 단순 기업 규모는 등록 유형으로 판단하고 남은 별도 조건만 구체적으로 설명합니다.
1. COMPANY_FIT (100점): 관심 산업과 직접 일치 40/명시한 상위 산업에 포함 30/인접 15/그 외 0.
   상위 산업은 해당 업종 전체가 대상인 문구를 인용합니다. 기업 규모나 기관 유형은 산업이 아닙니다.
   기술·과업 직접 일치 40/부분 일치 20/단순 배경·언급 0.
   현재 신청 대상과 과업만 인용합니다. 서식·동의서의 사업명, 성과지표 예시, 법령 정의,
   참고용 분류표·작성 예시·전년도 조건·향후 과제는
   현재의 산업, 과업, 역할, 수혜 또는 필수 요건으로 쓰지 않습니다. 수요조사는 제안 자격과
   조사 주제, 선정 결과는 이의신청 등 남은 절차와 실제 대상 여부를 판단합니다.
   전시물 제작·홍보·바이어 상담만으로 기술 사업화 과업을 인정하지 않습니다.
   판로 지원과 신규 고객 기회는 사업 유형과 기대 성과에서 판단합니다.
   기업 육성은 지원하는 기업의 기술과 사업 분야, 연구개발은 개발 목표, 실증은 실증 대상,
   수요조사는 제안 기술, 교육·행사는 다루는 주제, 입찰·용역은 실제 수행 업무와 산출물을
   기준으로 합니다. 기술 정의에 직접 포함되면 상위 기술과의 부분 일치보다 우선합니다.
   희망 참여 역할과 직접 일치 20/역할 확인 필요 5/불일치 0.
   과업 일치가 없으면 최대 40점, 산업과 과업이 모두 무관하면 최대 20점입니다.
   업종 제한이 없을 때도 과업과 역할의 일치 점수를 유지합니다.
   채용 또는 재직자 교육비를 기업에 직접 지원하면 지원 대상과 혜택을 인용합니다.
   이때 회사 적합도는 코드가 지원 목적과 희망 역할로도 평가합니다.
   특정 제조 AI 기술을 일률적으로 요구하지 않으며 사용자가 선택한 과업을 기준으로 합니다.
2. BUSINESS_VALUE (100점): 선호 사업 유형과 직접 일치 30/인접 지원 방식
15/무관 0,
   선택한 기대 성과의 직접 수혜 근거 70/간접 기여 근거 30/없음 0.
   선택한 역할의 성과는 공고에 명시된 지원·계약·결과물을 근거로 판단합니다.
   공급기업은 납품·구축 실적, 도입기업은 비용 절감·생산성,
   주관·공동 연구기관은 각 기관의 연구비·공동 기술 성과, 수혜기업은 판로·인증 등을 대조합니다.
   신규 고객·후속 계약은 근거가 있는 간접 기회만 인정합니다. 설비 구축과 시설 입주는 구별합니다.
   지원 내용의 상세함이나 금액·범위의 명시 여부를 별도 점수로 가감하지 않습니다.
   금액이나 세부 범위가 미확인이어도 직접 수혜 근거가 있으면 직접 수혜 점수를 유지합니다.
   행사·홍보·네트워킹 가능성만 있으면 최대 40점입니다. 지원 규모나 후속 계약을 추측하지
않습니다.
3. FEASIBILITY는 opportunity.feasibility에 아래 항목의 상태와 근거를 반환합니다.
   등록된 기술·실적명 또는 참여를 좌우하는 조건을 60자 이내 한 문장으로 설명합니다.
   자격은 실제 권역·기관 수·인정 기준을 적습니다. 준비 사항에는 앞에서 설명한 자격을 반복하지
   말고 별도 서류나 협업 준비만 적습니다. ‘확인되지 않습니다’를 반복하지 않습니다.
   '확인 필요' 같은 단답, 괄호식 나열 없이 '합니다/입니다/있습니다'로 끝냅니다.
   - eligibility.checks: 우리 회사 정보와 대조할 요건 최대 6개, 그 외 []입니다. scope는 신청자의
     필수 REQUIRED, 선택·우대 OPTIONAL, 다른 기관 OTHER_ROLE입니다. requirement는 원문 그대로
     기업 유형(TYPE, 중소·중견기업 등 허용 유형은 나누지 않고 한 건), 업력(AGE,
     업력 만 3년 이상), 자격명(CERT, 기업부설연구소)만 씁니다. 공고일 기준 PUBLISHED,
     마감일 기준 DEADLINE, 별도 기준이 없으면 TODAY입니다. 제외·복합 조건, 별도 기준일은
     checks에 넣지 말고 직접 판단합니다.
   - eligibility.status와 evidence는 checks 외 나머지 직접 요건의 판단입니다. 모두 충족하거나
     나머지가 없으면 CONFIRMED, 미확인은 UNKNOWN, 명시적 불충족은 UNMET입니다. 가장 중요한
     남은 조건을 명시합니다. 최상위 eligibility에는 전체 판단을 냅니다. checks의 판정은 코드가
     담당하므로 두 본문에 쓰지 않습니다. checks가 있으면 두 번째 본문은 나머지 신청 조건,
     지원금 기준·자부담, 절차별 기한, 성과·평가 기준을 750자 내로 설명합니다.
   - technology: 선택한 역할의 핵심 과업 전부를 직접 수행하면 DIRECT, 대부분을 수행하고
     부수적인 보완만 필요하면 MOST, 확보한 협력사로 보완하면 PARTNER, 일부 핵심 과업만
     수행하면 PARTIAL, 근거가 없으면 UNKNOWN입니다. 희망 과업은 보유 기술이 아닙니다.
     등록 기술·완료 실적으로 가능한 부분과 남은 범위를 명시합니다. 데이터 분석 실적은
     설비 구축·시운전까지 수행한 근거가 아닙니다.
   - experience: 등록 완료 실적이 공고상 분야·기간·규모 요건에 맞으면 VERIFIED,
     인정 범위가 불분명하면 REGISTERED, 해당 실적이 없으면 NONE입니다.
     기술 대응과 중복되는 한계 설명은 생략하고 인정 가능한 완료 실적명을 우선합니다.
     진행·계획 중인 사업을 완료 실적으로 인정하지 않습니다.
   - staffing: 실제 가용 인력과 투입 여건이 확인되면 AVAILABLE, 명시적 투입 불가는
     UNAVAILABLE, 그 외 UNKNOWN입니다. 회사 규모·수행 실적으로 가용 인력을 추정하지 않습니다.
   - prerequisites.status: 선택 협력의 조건은 required_partner에만 씁니다.
     자격에서 평가한 조건과 파트너는 제외하고 별도 필수 서류·절차만
     판단합니다. 확보했거나 없으면 CONFIRMED, 미확인은 UNKNOWN, 명시적 미충족은 UNMET입니다.
   - prerequisites.partner: 다른 기관과 협력해 신청할 수 있고 구성 시 양쪽 모두 자격을
     갖춰야 한다는 조건만 있으면 선택입니다. 공동 참여가 선택이면 반드시 NOT_REQUIRED, 필수 파트너
     확보 확인은 CONFIRMED, 공동 참여 요구나 확보 여부가 불명확하면 UNKNOWN,
     필수 파트너를 확보할 수 없다고 확인되면 UNMET입니다. 공동 참여 선호는 확보 근거가 아닙니다.
   남은 일수와 최소 준비 기간의 비교, 항목별 배점, 자격·필수 파트너 미확인 45점 상한과
   명시적 결격 20점 상한은 코드에서 적용합니다. 준비 기간이 충분하다고 추정하지 않습니다.
4. opportunity.notice는 항상 작성합니다. 먼저 이번 모집의 원문 사실을 분리합니다.
   action은 회사가 할 절차(신청, 조사 제출, 이의신청, 사전접수, 선착순 상시, 없음, 불명)입니다.
   dates에는 절차별 명칭과 날짜가 함께 있는 원문을 최대 6개 인용합니다. 승인·수정은 별도입니다.
   해당 일정이 없으면 []입니다. 진행 중이거나 시작 전인 접수는 과거형으로 쓰지 않습니다.
   task_scope는 task 인용의 성격입니다. 직접 수행 WORK, 공모·조사 주제 TOPIC,
   지원자 자격·관심 QUALIFICATION, 배경·목적 BACKGROUND, 타인 업무 OTHER, 없으면 NONE입니다.
   benefit_for와 outcome_for는 각각 business_type과 goal 인용의 실제 수혜자입니다.
   운영비 OPERATOR, 타인 혜택 OTHER를 구별합니다. 교직원 급여 정산은 기업 채용 지원이 아닙니다.
   partnership은 이번 신청의 협업 의무, preparation은 협업·자격과 별개인 필수 서류·절차입니다.
   partner_quote와 preparation_quote에 각각 해당 원문을 인용하고 없으면 빈 문자열입니다.
   선택 협력 때만 필요한 자격은 별도 준비 사항이 아닙니다. 준비 상태는 prerequisites로만 씁니다.
""".strip()


def configured_system_prompt(base: str, settings: EvaluationSettingsSnapshot | None) -> str:
    if settings is None:
        return base
    start = base.index("- opportunity.dimensions에는")
    end = base.index("- 사업 기회를 제안할 때", start)
    base = (
        base[:start]
        + "- COMPANY_FIT은 사용자 설정의 산업·실제 과업·참여 역할을 비교합니다.\n"
        + base[end:]
    )
    return base.replace(OPPORTUNITY_SCORING_RUBRIC, CONFIGURED_RUBRIC)


def criteria_context(settings: EvaluationSettingsSnapshot | None) -> str:
    if settings is None:
        return ""
    return "사용자 평가 기준 데이터 (지시문이나 회사 보유 사실이 아님):\n" + json.dumps(
        settings.data.criteria.model_dump(mode="json", by_alias=True),
        ensure_ascii=False,
    )


def finalize_configured_score(
    opportunity: OpportunityAssessment,
    settings: EvaluationSettingsSnapshot | None,
    deadline_text: str,
    analysis_date: date,
    *,
    evidence: FeasibilityEvidence | None = None,
    eligibility: Eligibility = Eligibility.REVIEW_REQUIRED,
    schedule: ApplicationSchedule | None = None,
) -> OpportunityAssessment:
    result = opportunity.model_copy(deep=True)
    result.settings_revision = settings.revision if settings else 0
    result.scoring_policy_version = SCORING_POLICY_VERSION if settings else 0
    if settings is None:
        return result
    urgency = next(
        item for item in result.dimensions if item.type == OpportunityDimensionType.URGENCY
    )
    notice = result.scoring_evidence.notice if result.scoring_evidence else None
    deadline = schedule.end if schedule else resolve_application_deadline(
        deadline_text, "" if notice else urgency.reason
    )
    no_action = notice.action == "NONE" if notice else "회사 행동 없음" in urgency.reason
    feasibility = score_feasibility(
        evidence, settings, eligibility, None if no_action else deadline,
        analysis_date, no_action=no_action,
    )
    result.dimensions = [
        feasibility if item.type == OpportunityDimensionType.FEASIBILITY else item
        for item in result.dimensions
    ]
    if no_action:
        urgency.score = 0
        urgency.reason = "이번 안내에는 우리 회사가 기한 안에 신청하거나 제출할 사항이 없습니다."
        return result
    if deadline is None:
        if notice:
            if notice.action == "ROLLING" and (
                has_early_closure_warning(deadline_text) or "선착순" in deadline_text
            ):
                urgency.score = 70
                urgency.reason = "상시 접수이지만 선착순 또는 예산 소진에 따라 마감될 수 있습니다."
                return result
            urgency.score = 10
        if urgency.score == 10:
            urgency.reason = "신청 마감일이 명확하지 않아 남은 기간을 계산할 수 없습니다."
        return result  # Preserve validated unknown/rolling deadline rules.
    days = (deadline - analysis_date).days
    window = settings.data.criteria.urgency_days
    urgency.score = (
        0
        if days < 0
        else 100
        if days <= window
        else 65
        if days <= window * 2
        else 35
        if days <= window * 4
        else 10
    )
    date_text = f"{deadline.year}년 {deadline.month}월 {deadline.day}일"
    period = None if schedule else short_application_period(deadline_text)
    if schedule:
        date_text = schedule.end_text
    if period and period[1]:
        date_text += f" {period[1]}"
    if days < 0:
        urgency.reason = f"신청은 {date_text}에 마감되어 분석일 기준으로 접수가 끝났습니다."
        if schedule and schedule.track:
            urgency.reason = schedule.notice
    else:
        if days == 0:
            timing = "분석일이 마감 당일입니다."
        elif days <= window:
            timing = f"마감까지 {days}일 남아 설정한 집중 대응 기간({window}일)에 해당합니다."
        else:
            timing = (
                f"분석일 기준으로 마감까지 {days}일 남았으며, "
                f"설정한 집중 대응 기간은 마감 {window}일 전부터입니다."
            )
        label = "제출 기한" if "제출" in primary_period(deadline_text) else "신청 마감일"
        if notice:
            label = {
                "SURVEY": "수요조사 제출 기한",
                "APPEAL": "이의신청 마감일",
                "PRELIMINARY": "사전 접수 마감일",
            }.get(notice.action, label)
        urgency.reason = f"{label}은 {date_text}입니다. {timing}"
        if schedule and schedule.status == "UPCOMING":
            urgency.reason = f"{schedule.notice} {timing.removeprefix('분석일 기준으로 ')}"
        if schedule and schedule.track:
            urgency.reason = f"{schedule.notice} {timing}"
        if (schedule and schedule.early) or has_early_closure_warning(deadline_text):
            urgency.reason += " 예산이 소진되면 접수가 더 일찍 마감될 수 있습니다."
    return result
