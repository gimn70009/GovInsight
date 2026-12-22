from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import Field

from app.core.schemas import CamelCaseModel
from app.domains.analysis.context.company_profile import BISTELLIGENCE_PROFILE, CompanyProfile


class RegisteredProject(CamelCaseModel):
    title: str = Field(min_length=1, max_length=150)
    description: str = Field(max_length=1000)
    status: Literal["COMPLETED", "IN_PROGRESS", "PLANNED"]


class RegisteredCertification(CamelCaseModel):
    name: str = Field(min_length=1, max_length=150)
    expires_on: date | None = None
    status: Literal["HELD", "NEEDS_VERIFICATION", "EXPIRED"]


class RegisteredCompany(CamelCaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: Literal[
        "UNKNOWN", "SME", "MID_SIZED", "LARGE", "SOLE_PROPRIETOR", "RESEARCH", "NONPROFIT"
    ]
    location: str = Field(max_length=200)
    established_on: date | None = None
    description: str = Field(max_length=2000)
    industries: list[str] = Field(min_length=1, max_length=16)
    technologies: list[str] = Field(min_length=1, max_length=46)
    projects: list[RegisteredProject] = Field(max_length=20)
    certifications: list[RegisteredCertification] = Field(max_length=20)


class EvaluationCriteria(CamelCaseModel):
    industries: list[str] = Field(min_length=1, max_length=16)
    tasks: list[str] = Field(min_length=1, max_length=46)
    roles: list[str] = Field(min_length=1, max_length=9)
    business_types: list[str] = Field(min_length=1, max_length=12)
    goals: list[str] = Field(min_length=1, max_length=3)
    preparation_days: int | None = Field(default=None, ge=1, le=365, strict=True)
    participation_mode: Literal["ANY", "SOLO", "CONSORTIUM"]
    urgency_days: int = Field(ge=1, le=365, strict=True)
    preset: Literal["FIT", "GROWTH", "FEASIBILITY"]


class EvaluationSettingsData(CamelCaseModel):
    company: RegisteredCompany
    criteria: EvaluationCriteria


class EvaluationSettingsSnapshot(CamelCaseModel):
    # Revision zero is the backend's effective default configuration, before any save.
    revision: int = Field(ge=0)
    data: EvaluationSettingsData


KST = timezone(timedelta(hours=9))
COMPANY_TYPES = {
    "SME": "중소기업",
    "MID_SIZED": "중견기업",
    "LARGE": "대기업",
    "SOLE_PROPRIETOR": "개인사업자",
    "RESEARCH": "대학·연구기관",
    "NONPROFIT": "비영리기관",
}


def certificate_status(cert: RegisteredCertification, as_of: date) -> str:
    if cert.expires_on and cert.expires_on < as_of:
        return "EXPIRED"
    return cert.status


def completed_years(start: date, as_of: date) -> int:
    return as_of.year - start.year - ((as_of.month, as_of.day) < (start.month, start.day))


def profile_for_settings(
    settings: EvaluationSettingsSnapshot | None, as_of: date | None = None,
) -> CompanyProfile:
    if settings is None:
        return BISTELLIGENCE_PROFILE
    company = settings.data.company
    today = as_of or datetime.now(KST).date()
    origin = "사용자 등록" if settings.revision else "우리 회사 정보 기본값"
    facts = []
    unknown = [
        "현재 투입 가능한 인력·예산 및 필수 파트너 확보 여부",
    ]
    if company.type in COMPANY_TYPES:
        facts.append(f"{origin} 기업 유형: {COMPANY_TYPES[company.type]}")
    else:
        unknown.append("기업 유형")
    if company.established_on and company.established_on <= today:
        years = completed_years(company.established_on, today)
        facts.append(f"{origin} 설립일: {company.established_on} ({today} 기준 만 {years}년)")
    else:
        unknown.append("설립일 및 업력")
    if not company.location.strip():
        unknown.append("소재지")
    status_labels = {
        "HELD": f"{origin} 보유 정보",
        "NEEDS_VERIFICATION": "확인 필요",
        "EXPIRED": "만료",
    }
    for cert in company.certifications:
        expiry = f", 유효기한 {cert.expires_on}" if cert.expires_on else ""
        status = certificate_status(cert, today)
        facts.append(f"인증·자격 {cert.name}: {status_labels[status]}{expiry}")
    if not company.certifications:
        unknown.append("인증·자격 보유 여부 (미등록이며 미보유로 확정하지 않음)")
    cases = []
    for project in company.projects:
        text = f"{project.title}: {project.description}".rstrip(": ")
        if project.status == "COMPLETED":
            cases.append(f"{origin} 완료 실적: {text}")
        else:
            status = "진행 중" if project.status == "IN_PROGRESS" else "계획 단계"
            facts.append(f"{status} 과제 (완료 실적 아님): {text}")
    if not cases:
        unknown.append("완료 수행 실적")
    return CompanyProfile(
        company_name=company.name,
        description=company.description,
        verified_facts=tuple(facts),
        business_areas=tuple(company.industries),
        services=tuple(company.technologies),
        technologies=tuple(company.technologies),
        target_industries=tuple(company.industries),
        relevant_project_types=tuple(company.technologies),
        case_studies=tuple(cases),
        location=company.location,
        evidence_limitations=(
            "사용자 등록 사실은 자격 판단에 반영하며 서류 제출·심사 완료와 구분함"
            if settings.revision
            else "최초 저장 전 우리 회사 정보의 기본값이며 사용자 확인 정보가 아님",
            "관심 산업·과업과 참여 의향은 보유 역량·완료 실적·확보된 파트너가 아님",
        ),
        unknown_fields=tuple(unknown),
    )
