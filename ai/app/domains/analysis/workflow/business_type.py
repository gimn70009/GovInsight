"""Validate classification evidence without an additional model or external request."""

import logging
import re
from dataclasses import dataclass

from app.domains.analysis.schemas.business_type import (
    BusinessTypeAssessment,
    BusinessTypeEvidence,
    BusinessTypeReview,
)
from app.domains.analysis.schemas.request import AnalysisDocumentRequest

logger = logging.getLogger(__name__)

VALIDATOR_VERSION = "business-type-v10-primary-evidence"

BUSINESS_TYPE_INSTRUCTIONS = """
comparison_summary.notice_kind에 먼저 이번 공고가 요청하는 행동을 기준으로 성격 하나를 선택합니다.
SUPPORT=지원사업 모집, OPERATOR=수행·운영기관 모집, PROCUREMENT=입찰·용역,
DEMAND_SURVEY=사전 수요조사, CONTEST=공모전·경진대회, DESIGNATION_RECRUITMENT=지정 모집,
AWARD=포상·표창 모집, RESULT=결과 발표, REGULATION=지침·규정 안내,
ADMINISTRATIVE=행정처분·승인, BRIEFING=설명회·행사 안내, GENERAL=기타 일반 안내.
불분명하면 null입니다.
SUPPORT, OPERATOR, PROCUREMENT일 때
실제 지원·과업이 확인되면 comparison_summary.business_type을 작성합니다.
나머지는 business_type을 null로 둡니다.
본 신청과 별도로 희망 분야를 조사하는 가신청은 DEMAND_SURVEY입니다.
참고로 첨부한 본 사업의 예정 지원금,
작성 지침의 예시와 서식 열 제목은 현재 지원 근거에서 제외합니다.
다음 코드 중 실제 핵심 지원 활동 하나만 primary_type으로 선택합니다.
RND=연구개발(R&D), DEMONSTRATION=실증·시범, COMMERCIALIZATION=제품화·사업화,
ADOPTION=설비·시스템 도입, CERTIFICATION=시험·인증, SPACE=공간·입주,
MARKET=판로·마케팅, EXPORT=수출·해외진출, FINANCE=자금·금융, INVESTMENT=투자·투자유치,
WORKFORCE=채용·고용지원, EDUCATION=교육·인재양성, ADVISORY=컨설팅·전문지원,
SURVEY=조사·정책연구, IP=지식재산·특허, STARTUP=창업·보육,
TRANSFER=기술이전·거래, SAFETY=안전·작업환경 개선,
COST_RELIEF=경영안정·비용지원, QUALIFICATION=자격·기량검증, WORK_EXPERIENCE=일경험·취업연계,
DATA=데이터·정보지원, INTERNATIONAL=국제협력·교류, NETWORKING=행사·네트워킹, COMPREHENSIVE=종합지원.
- 공과금·보험료 등 고정비 경감은 COST_RELIEF, 개인 기량·자격 검증은 QUALIFICATION입니다.
  인턴십·직무 체험은 WORK_EXPERIENCE, 채용 보조금은 WORKFORCE입니다.
  데이터 확보·공급은 DATA, 해외기관 협력은 INTERNATIONAL, 교류회 운영은 NETWORKING입니다.
  독립 사업을 통합 모집하고 공통 핵심 활동이 없을 때만 COMPREHENSIVE입니다.
  여러 수출사업을 묶었다면 EXPORT입니다. 지원 수단인 바우처만으로 비용지원으로 분류하지 않습니다.
- 공고가 지금 무엇을 요청하는지 먼저 구분합니다. 선정 결과 발표, 규정 개정·고시,
  포상·표창 후보 모집은 신규 지원사업 모집과 다릅니다.
  지정·인증 등의 신청이 이미 접수되어 이해관계인의 의견서를 받는 공고는 일반 공지입니다.
  제목의 신청이라는 단어와 의견 제출 기간을 신규 지정 신청 모집으로 읽지 않습니다.
  실제 신규 신청·참여기업 모집이 함께 있으면 해당 모집은 별도로 유지합니다.
  규정 속 신청서와 예시를 현재 모집으로 읽지 않습니다.
  지정·선정 모집도 현재 지원 활동과 구별하며
  별도 심사나 향후 연계 혜택을 확정 지원으로 바꾸지 않습니다.
- 공모·입찰이라는 단어가 있어도 우선협상 대상자 등의 선정 결과를 공고하는 글은 결과 안내입니다.
  선정 공고라는 제목만으로 확정하지 않고 본문의 현재 결과 발표를 확인합니다.
  실제 추가 모집·신청 요청이 함께 있으면 해당 모집을 보존합니다.
- 제안요청서의 목차에 적힌 신청서·서식 목록은 실제 서식 본문과 구별합니다.
  사업 예시 표와 작성 예시는 현재 확정된 과업·지원 항목의 근거로 쓰지 않습니다.
  정부인증 서비스·인증기관이라는 수식어만으로 CERTIFICATION을 만들지 않습니다.
  상담사의 역량 강화 코칭·교육훈련 운영은 EDUCATION이며 홈페이지 운영은 부대 과업입니다.
- 참가자가 아이디어·성과물·시제품을 출품하고 심사·시상하는 공모전·경진대회는
  지원 유형과 별개의 공고 성격입니다. 제목만으로 판단하지 않고 현재 대회 개최와
  상금·시상 내용을 확인합니다. 공모전 운영기관 모집이나 수상기업 대상 후속 지원은
  해당 사업의 실제 과업·지원 활동으로 분류합니다.
- 지원 규모 표의 감축설비 투자비 보조는 ADOPTION이며, 투자라는 말만으로 FINANCE가 아닙니다.
  해외 진출이라는 목적보다 현재 제공하는 설비·조사 등 구체적인 지원 항목을 우선합니다.
  수요조사라는 제목이어도 선정기업에 수출기회·수출상담회를 제공하면 EXPORT입니다.
  접수 기간에 나열된 사업명은 활동 근거로 쓰지 않습니다.
- 수요조사는 제목만으로 조사용역이나 지원사업으로 분류하지 않습니다.
  현재 지원 대상 선정이 아닌 신규사업 기획용 의견 수렴이라고 명시된 경우 일반 공지입니다.
  배경 설명의 향후 R&D 예산은 현재 지원이 아닙니다. 수요조사 수행기관 모집이나
  현재 신청기업에 실제 제공하는 지원이 함께 있으면 그 활동을 별도로 확인합니다.
- 연구개발기관·R&D기관은 수행기관의 명칭이며 그 단어만으로 RND를 정하지 않습니다.
  기관 모집은 수행내용을 확인합니다. 신뢰성인증·성능시험 서비스는 CERTIFICATION입니다.
  가./나./바. 등 한글 항목 번호 뒤의 수행내용과 선정목적도 읽습니다.
  후보과제 선정 단계의 컨설팅과 최종 지정 이후의 실증·R&D 지원을 구별합니다.
- 개요·목적·지원 내용을 문단 단위로 함께 읽습니다.
  제도에 시범적으로 참여하는 활동은 DEMONSTRATION입니다.
  결과 안내의 사업명이나 설비 도입 가능성만으로 ADOPTION을 만들지 않습니다.
  인용이 원문에 있다는 사실만으로 충분하지 않습니다.
  선택 유형의 실제 지원 활동을 입증하는 근거가 필요합니다.
- 제목·기관·업종·우리 회사 정보만으로 분류하지 않습니다.
  현재 모집의 사업 목적과 지원 내용·과업을 확인합니다.
- 수출기업의 인증 비용 지원은 CERTIFICATION, 설비 도입 보조금은 ADOPTION입니다.
  사업비·보조금·바우처가 있다는 이유만으로 FINANCE로 정하지 않습니다.
  FINANCE는 융자·보증·투자 등 자금 조달입니다.
- 창업기업 대상이라는 사실은 유형이 아닙니다. 실증 과제를 지원하면 DEMONSTRATION입니다.
  인증 보유 자격, 연구개발 실적, 과거 지원, 향후 연계, 타 사업·작성 예시는 지원 내용이 아닙니다.
- 수행·공급·운영기관 모집은 그 기관의 실제 과업을 기준으로 합니다.
  제안요청서의 과업 범위·주요 내용을 확인하고 explanation에 모집 역할을 밝힙니다.
  조사·현황 분석·적용방안 검토가 주된 연구용역은 SURVEY이며,
  제목에 연구가 있다는 이유만으로 기술개발을 뜻하는 RND로 정하지 않습니다.
  생산설비의 설치·교체를 지원하는 사업은 ADOPTION입니다.
  공모전 입상작·수상자·당선작 발표는 신규 공모가 아닌 결과 안내입니다.
- 복합 사업은 먼저 실제 제공하는 활동과 주된 산출물을 파악합니다. 명시된 핵심 지원·주된 과업을
  우선하고, 여러 활동이 있으면 주된 예산·성과물이 어디에 쓰이는지 확인합니다.
  사전 진단, 필수 이수 교육, 부대 컨설팅, 선택 혜택을 주된 지원으로 고르지 않습니다.
  예를 들어 설비 구축과 사용 교육이 묶이면 ADOPTION, 설비 사용법 교육만 제공하면 EDUCATION입니다.
  순서나 단어 빈도를 우선하지 않습니다. 동등한 독립 사업만 원문의 지원 항목 순서로 하나를 택합니다.
  대표 활동이 드러나는 원문을 첫 번째 근거로 넣고 보조 활동만 담은 문장은 제외합니다.
- 채용·고용유지 지원은 WORKFORCE, 교육·훈련 제공은 EDUCATION입니다.
  현황조사·정책연구 과업은 SURVEY, 개별 기업 진단과 자문은 ADVISORY입니다.
  해외 인증 취득은 CERTIFICATION, 수출 상담·해외 전시 참가 지원은 EXPORT,
  일반 판로·마케팅 지원은 MARKET입니다. 대출·보증은 FINANCE, 투자자 연결은 INVESTMENT입니다.
  지식재산 출원·보호는 IP, 기술 거래·이전은 TRANSFER, 종합 창업보육은 STARTUP입니다.
  안전시설·작업환경 개선이 목적이면 SAFETY, 생산설비·시스템 도입이 목적이면 ADOPTION입니다.
  나머지 실제 지원 활동이나 유형1·유형2의 차이는 details에 최대 5개 짧은 문장으로 설명합니다.
- explanation은 '어떤 일을 지원하는 사업인지' 쉬운 말로 1~2문장 설명합니다.
  코드·유형명·일반적인 사전 정의만 반복하거나 장문의 원문을 복사하지 않습니다.
- sources에는 그 설명을 뒷받침하는 현재 원문 발췌 1~4개를 그대로 넣습니다.
  첫 인용만으로 대표 활동을 확인할 수 있어야 합니다. 표라면 구분과 지원 규모를 함께 인용하고,
  목차·예시·서식은 제외합니다. 부가 근거가 불확실하면 첫 인용만 넣습니다.
  본문은 origin=NOTICE_BODY, attachment_name=null로 씁니다.
  첨부는 origin=ATTACHMENT와 정확한 파일명을 씁니다.
  서로 떨어진 문장을 하나의 발췌로 합치거나 요약·말바꾸기하지 않습니다.
  활동이 확인되는 짧고 연속된 원문 구간을 고르고 문장부호도 그대로 보존합니다.
  이전 버전, 검색결과, 요약, 생략 표시, 신청 양식의 작성 예시는 근거로 쓰지 않습니다.
- 선정 결과·일반 안내·직원 채용·설명회 공지만 있거나
  이 25개 유형에 해당하는 활동이 확인되지 않으면 null입니다.
  일반 공지임이 확인된 경우 proposal.document_type=GENERAL_NOTICE로 그 판단을 보존합니다.
  유형이 null이더라도 실제 사업 모집이면 해당 사업 문서 분류를 유지합니다.
"""

_FORM = re.compile(
    r"(?m)^[ \t\[<(【]*(?:붙임|별첨|별지|서식)\s*(?:제\s*)?\d"
    r"|^[ \t\[<(【]*작성\s*예시"
)
_NON_NOTICE = re.compile(r"예시|견본|FAQ|참고자료|신청서|계획서|동의서|서식|양식|협약서", re.I)
_UNSUPPORTED = re.compile(
    r"전년도|지난해|타\s*사업|다른\s*사업|작성\s*예시|지원\s*(?:제외|없음|불가|하지)"
    r"|미지원|후속|향후|추후|연계\s*가능|참고용|일부 원문 생략"
)


def _is_notice_heading(line: str) -> bool:
    # A numbered attachment can be the actual notice, not an application form.
    return bool(re.search(r"공고|모집\s*안내|사업\s*안내", line)) and not bool(
        _NON_NOTICE.search(line) or re.search(r"작성\s*예시", line)
    )


def _without_later_designation_support(text: str) -> str:
    introduction = re.sub(r"\s+", "", text[:6000])
    if not re.search(r"후보과제(?:를)?모집", introduction) or not re.search(
        r"선정목적[:：]?.{0,120}후보과제.{0,120}컨설팅.{0,120}지원", introduction,
    ):
        return text
    heading = re.compile(r"※[^□◦※\r\n]{0,100}지정목적[^□◦※\r\n]{0,60}지원내용")
    boundary = re.compile(r"[□◦]|\[파일:")
    parts, cursor = [], 0
    for match in heading.finditer(text):
        if match.start() < cursor:
            continue
        end = boundary.search(text, match.end())
        parts.extend((text[cursor:match.start()], "\n[참고 구간 제외]\n"))
        cursor = end.start() if end else len(text)
    return "".join(parts) + text[cursor:]


def _without_reference_sections(text: str) -> str:
    text = _without_later_designation_support(text)
    contents = re.search(
        r"(?m)^[ \t【\[(]*목[ \t]*차[ \t】\])]*\r?$|[<〈《][ \t]*목[ \t]*차[ \t]*[>〉》]", text,
    )
    if contents:
        outline = text[contents.end():contents.end() + 10_000]
        first = None
        for body in re.finditer(
            r"(?<!\S)([ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+|[1-9]\d?)(?:\.\s*|\s+)"
            r"(사업|과업|연구|지원)[ \t]*(개요|목적|내용|범위|목표|안내)(?=\s|$)", outline,
        ):
            # Without printed page numbers, require the first chapter to repeat.
            if body.groups() == first or (first is None and len(re.findall(
                r"(?m)^.{1,120}\d+[ \t]*\r?$", outline[:body.start()],
            )) >= 3):
                text = (
                    text[:contents.start()] + "\n[참고 구간 제외]\n"
                    + text[contents.end() + body.start():]
                )
                break
            first = first or body.groups()
    example = re.compile(
        r"(?m)^(?:[^\r\n]{0,80}[（(]예시[）)]"
        r"|[<〈《【\[][^\r\n]{0,80}예시[ \t]*[>〉》】\]])[ \t]*$",
    )
    boundary = re.compile(r"(?m)^[ \t]*(?:[□■]|[0-9]+[.)][ \t]*|\[파일:)")
    parts, cursor = [], 0
    for match in example.finditer(text):
        if match.start() < cursor:
            continue
        end = boundary.search(text, match.end())
        parts.extend((text[cursor:match.start()], "\n[참고 구간 제외]\n"))
        cursor = end.start() if end else len(text)
    return "".join(parts) + text[cursor:]


def _notice_part(text: str) -> str:
    text = text[:200_000]
    members = list(re.finditer(r"(?m)^\[파일: (.+?)\]\s*$", text))
    if members:
        selected = []
        for index, member in enumerate(members):
            name = member.group(1)
            if _NON_NOTICE.search(name) and not re.search(r"공고|모집|안내", name):
                continue
            end = members[index + 1].start() if index + 1 < len(members) else len(text)
            selected.append(member.group(0) + "\n" + _notice_part(text[member.end() : end]))
        return "\n".join(selected)
    text = _without_reference_sections(text)
    text = re.sub(
        r"(?m)^[^\r\n\t]{701,}\r?$",
        lambda line: re.sub(r"(?<=\S) +(?=\[(?:붙임|별첨|별지|서식) *\d+\])", "\n", line[0]),
        text,
    )
    for marker in _FORM.finditer(text):
        line_end = text.find("\n", marker.start())
        line = text[marker.start() : line_end if line_end >= 0 else len(text)]
        if not _is_notice_heading(line):
            return text[: marker.start()]
    return text


_ACTIVITY = {
    "RND": (
        r"(?:R&D|연구개발(?!단계)|기술개발|공동연구(?!개발))"
        r"(?!(?:\([^)]{0,12}\))?\)?(?:기업|인력|실적|기관))"
    ),
    "DEMONSTRATION": r"실증|테스트베드|PoC|시범(?:사업|운영|적용|적으로참여)|현장검증",
    "COMMERCIALIZATION": r"시제품|제품화|사업화|양산(?!성능)|제품고도화|제품디자인",
    "ADOPTION": (
        r"공정자동화(?:시스템)?(?:를|을)?(?:구축|도입|설치)|인프라구축|시스템(?:을)?구축|시스템(?:을)?도입|솔루션도입|(?:설비|시설)(?:를|을|의)?(?:도입|구축|개선|교체|구매|설치|지원|투자비)"
        r"|장비도입|장비구축|시설개선|(?<!작업)(?<!근무)(?<!노동)환경개선|환경조성|스마트공장|공정개선"
    ),
    "CERTIFICATION": (
        r"인증(?:을|의)?(?:취득|획득|비용|수수료|시험|지원)|(?<!정부)인증(?!기업|기관|업체|보유|실적)|시험평가|시험비"
        r"|제3자검증|배출량검증|성능시험|규격시험"
    ),
    "MARKET": (
        r"판로|(?<!해외)(?<!수출)마케팅|(?<!해외)전시회|(?<!해외)박람회"
        r"|구매상담|수입상담|수입전(?:개최|참가|전시)|(?<!해외)(?<!글로벌)시장진출"
    ),
    "EXPORT": (
        r"수출(?:지원|마케팅|상담|바우처|판로|촉진|기회|역량강화)|글로벌시장진출|해외(?:진출"
        r"|시장(?:진출|개척)|마케팅|전시회|박람회|바이어)|무역사절단"
    ),
    "FINANCE": r"융자|이차보전|이자지원|신용보증|기술보증|보증지원|정책자금",
    "INVESTMENT": (
        r"직접투자|투자유치(?!전담기구)|투자자(?:매칭|연결|상담)"
        r"|투자상담회|IR(?:피칭|데모데이|행사)"
    ),
    "WORKFORCE": (
        r"채용지원|고용지원|고용유지|고용장려|인건비(?:를)?지원"
        r"|일자리매칭|인력채용"
    ),
    "EDUCATION": (
        r"인력양성|인재양성|교육(?:을)?(?:지원|운영|제공|실시|과정|훈련)|직무교육"
        r"|훈련지원|훈련과정|역량강화코칭|실무교육|사용자교육|활용교육|전문인력양성"
    ),
    "ADVISORY": (
        r"컨설팅|기술지도|전문자문|법률지원|회계지원|(?:법률"
        r"|노무|회계)상담|고충상담|경영진단|전문가자문"
    ),
    "SURVEY": (
        r"정책연구|조사용역|시장조사|(?:기초자료|현황|실태|사례|타당성)조사"
        r"|현황분석|(?:기본구상|기본계획|개선방안)(?:안)?(?:수립|검토)"
    ),
    "IP": (
        r"(?:특허|상표|디자인|지식재산권?)(?:의|을|를)?(?:출원"
        r"|등록비|분석|보호|분쟁|확보|전략|비용|창출)|출원비(?:용)?지원"
    ),
    "STARTUP": (
        r"창업(?:보육|패키지|준비지원|기업보육)|(?:창업"
        r"|기업)액셀러레이팅|액셀러레이팅프로그램|보육프로그램|창업인큐베이팅"
    ),
    "TRANSFER": r"기술(?:이전|거래|매칭|중개)|기술실시권|기술라이선스",
    "SAFETY": (
        r"(?:작업|근무|노동)환경(?:을)?개선|산업안전(?:을)?(?:개선|예방)|산업재해예방|안전환경(?:개선|[(])|안전시설(?:을)?(?:설치"
        r"|개선)|위험요인(?:을)?(?:제거|개선)|안전장비(?:를)?(?:지원|구매)"
    ),
    "COST_RELIEF": (
        r"(?:공과금|보험료|임차료|고정비용?|임대료|전기요금|경영안정)(?:등|및|부담"
        r"|에|을|를|사용|완화|경감|납부|일부|이|가능한|의|·|,"
        r"|비용){0,12}(?:바우처|지원금|지원|보조|경감|완화)"
    ),
    "QUALIFICATION": (
        r"(?:기량|기능|숙련도|직무능력)(?:검증|검정|평가)|자격(?:시험|검정"
        r"|검증)(?!서류)"
    ),
    "WORK_EXPERIENCE": (
        r"일경험|직무체험|현장실습|취업연계|인턴십(?:을)?(?:지원|기회|제공|운영"
        r"|프로그램)|직접과업을?수행.{0,25}직무역량"
    ),
    "DATA": (
        r"데이터(?:셋|세트)?(?:를|의)?(?:확보|수집|구축|가공|제공|공급|구매"
        r"|개방|바우처)|(?:산업|시장|기술)정보(?:를)?제공"
    ),
    "INTERNATIONAL": (
        r"국제(?:교류|협력)(?:프로그램|사업운영|활동|네트워크|체계|행사)"
        r"|(?:국가간|해외기관과의|양국간)(?:교류|협력)|(?:무역"
        r"|투자)·교역지원(?:전용)?창구운영|해외기관(?:과|간)교류"
    ),
    "NETWORKING": (
        r"(?:네트워킹|교류회|간담회|포럼|세미나|컨퍼런스)(?:행사|프로그램|를|을"
        r"|참가|참여|비용){0,3}(?:운영|지원|개최|제공)|네트워킹기회"
    ),
    "COMPREHENSIVE": (
        r"(?:종합|패키지|통합|복합)지원(?!센터|기관|단)|지원사업(?:을|의)?통합(?:공고|모집)"
    ),
    "SPACE": r"입주|사무공간|보육공간|공간지원|공간제공|연구공간",
}


def _supports_activity(code: str, text: str) -> bool:
    value = re.sub(r"\s+", "", text)
    if code == "ADOPTION":
        value = re.sub(r"(?:협력|교류|협업|통상|교역)(?:기반|네트워크)?인프라구축", "", value)
    activity = re.search(_ACTIVITY[code], value, re.I)
    if not activity or _UNSUPPORTED.search(text):
        return False
    if code == "COMPREHENSIVE":
        if re.search(r"(?:수출|해외진출|인력양성|창업|연구개발)지원사업통합(?:공고|모집)", value):
            return False
        if sum(
            1 for name, pattern in _ACTIVITY.items()
            if name != code and re.search(pattern, value, re.I)
        ) < 2:
            return False
    # An actual benefit can still be a secondary one in the same quotation.
    if re.search(
        r"(?:부가지원|추가지원|부대지원|보조지원|선택사항|부대과업|부가서비스|추가로|부가적으로)"
        r"(?:(?!핵심지원|주된지원|주된과업|주요산출물|주지원)[^.;。]){0,60}$",
        value[:activity.start()],
    ) or re.match(
        r"[^,.;。]{1,18}(?:추가로|부가적으로|부수적으로|부가서비스로|선택적으로)(?:제공|지원|실시)",
        value[activity.start():],
    ):
        return False
    if re.search(
        r"지원대상|신청자격|보유자격|접수마감|접수기간|제출기한|접수기한|제출마감|신청마감", value
    ) and not re.search(
        r"(?:비용|취득비|제작비|개발비|구축비)(?:를|을)?지원|지원합니다|제공합니다|수행합니다",
        value,
    ):
        return False
    if code in {"INTERNATIONAL", "DATA", "NETWORKING", "WORK_EXPERIENCE", "QUALIFICATION"}:
        if re.search(r"(?:운영|제공|개최|접수|실시|신청|검증|참가|공급|시행|추진)", value):
            return True
    return bool(re.search(
        r"지원|제공|수행|구축|도입|모집|융자|입주|개발|실증|컨설팅|개최|매칭", value,
    )) or (
        code == "DEMONSTRATION" and bool(re.search(r"시범.{0,80}(?:참여|적용|허용|유지)", value))
    ) or (
        code in {"ADOPTION", "SAFETY"} and bool(re.search(
            r"설치|교체|개선|구매|(?:설비|시설)(?:의)?투자비", value,
        ))
    ) or (
        code == "EDUCATION" and bool(re.search(r"코칭|교육|훈련", value))
    ) or (
        code == "SURVEY" and bool(re.search(r"조사|분석|검토|수립", value))
    )


def _filed_application_opinion(heading: str, sources: list[str]) -> bool:
    if not re.search(r"(?:지정|인증|허가|승인).{0,16}신청", heading) or re.search(
        r"모집|공모|접수|입찰|(?:신규|추가)신청", heading
    ):
        return False
    # Do not suppress new applications merely because the same paragraph mentions opinions.
    new_application = (
        r"(?:모집|공모)(?:합니다|한다|하고자|하오니|공고|안내|대상|기간)"
        r"|(?:지정|인증|허가|승인|지원|참여)신청(?:서)?(?:을|를)?(?:받|접수)"
        r"|(?:제안서|사업계획서|(?<!이의)(?<!의견)신청서)(?:를|을)?(?:작성하여)?제출"
        r"|(?<!의견)(?<!이의)신청(?:기간|기한|방법|대상|하세요|하시기|바랍니다)"
    )
    if any(re.search(new_application, re.sub(r"\s+", "", text)) for text in sources):
        return False
    introductions = [re.sub(r"\s+", "", text[:6000]) for text in sources]
    return any(
        not re.search(
            r"전년도|지난해|과거|예시|견본|참고자료|모집하지않|공모하지않"
            r"|(?:신청|접수|제출).{0,25}(?:받지않|요구하지않|필요없|필요하지않|없습니다)"
            r"|(?:모집|접수|신청).{0,20}(?:종료되|마감되|완료되|마감하였|종료하였)",
            text,
        )
        and re.search(r"(?:지정|인증|허가|승인)신청이(?:있어|있으므로|접수되어|접수되었)", text)
        and re.search(
            r"(?:이해관계인|이해관계자|주민).{0,220}(?:의견서?|이의신청).{0,160}(?:제출|접수)",
            text,
        )
        for text in introductions
    )


def _planning_demand_survey(title: str, sources: list[str]) -> bool:
    if "수요조사" not in title or re.search(
        r"수요조사.{0,15}(?:용역|수행기관|조사기관|운영기관)|추가모집|재공모|신규모집", title,
    ):
        return False
    # Keep actual recruitment or benefits even when a planning survey is also mentioned.
    mixed = (
        r"(?:지원대상|수혜|수행)(?:기업|기관|과제)(?:을|를)?(?:신규|추가)?모집"
        r"|(?:이번|본)수요조사(?:참여|응답)(?:기업|기관).{0,80}(?:제공|지원)"
        r"|(?:참여기업|수혜자|지원대상자?|신청기업|참여기관|주관기관)(?:을|를)?(?:신규|추가)?모집(?:합니다|하오니|공고)"
        r"|본신청(?:을|도)?(?:동시|함께)?(?:받습니다|접수합니다)"
    )
    if any(re.search(mixed, re.sub(r"\s+", "", text)) for text in sources):
        return False
    proof = (
        r"(?:본|금번|이번)?수요조사는.{0,100}선정(?:하는것이|이)?(?:아닌|아니라)"
        r".{0,100}의견(?:을)?수렴"
    )
    for text in sources:
        for sentence in re.split(r"[。!?]|(?<=\.)\s+|\n\s*\n", text[:6000]):
            value = re.sub(r"\s+", "", sentence)
            if re.search(r"전년도|지난해|과거|예시|견본", value):
                continue
            if "가신청" in title and re.search(
                r"(?:수요|희망분야|참여의향|참여의사).{0,50}(?:사전가신청|가신청(?:공고|접수|조사))"
                r"|(?:사전가신청|가신청).{0,50}(?:수요파악|수요조사|희망분야조사)", value,
            ) and not re.search(r"가신청(?:이|은)?(?:아닌|아니|없)", value):
                return True
            if re.search(proof, value) and not re.search(
                r"의견(?:을)?수렴.{0,12}(?:아니|아님|아닙|않)", value,
            ):
                return True
    return False


def _contest_notice(title: str, sources: list[str]) -> bool:
    title_pattern = (
        r"(?:공모전|대회|챌린지)(?:참가자|참가팀|참여자|참여팀)?"
        r"(?:모집|접수|공고|개최|안내)(?:수정|연장|추가)?(?:공고)?$"
    )
    action = (
        r"(?:공모전|경진대회|대회)(?:를|을)?(?:(?:다음|아래)과같이)?"
        r"(?:개최합니다|개최하오니|개최하고자|공고하오니|진행합니다)"
    )
    prize = r"시상(?:내역|계획|규모)|(?:상금|장관상|상품)(?:을|은|의|과|\(|형태|지급)|상금$"
    if not re.search(title_pattern, title) or re.search(r"운영기관|수행기관|대행용역", title):
        return False
    has_action = has_prize = False
    for text in sources:
        introduction = text[:6000]
        sentences = [
            re.sub(r"\s+", "", sentence)
            for sentence in re.split(r"[。!?]|(?<=\.)\s+|\n\s*\n", introduction)
            if not re.search(r"전년도|지난해|과거|예시|견본|참고자료|개최하지않", sentence)
        ]
        has_action |= any(re.search(action, sentence) for sentence in sentences)
        has_prize |= any(re.search(prize, sentence) for sentence in sentences)
    return has_action and has_prize


def _notice_kind(title: str, sources: list[str]) -> str | None:
    heading = re.sub(r"\s+", "", title)
    if _planning_demand_survey(heading, sources):
        return "DEMAND_SURVEY"
    if _contest_notice(heading, sources):
        return "CONTEST"
    if _filed_application_opinion(heading, sources):
        return "GENERAL"
    introductions = [re.sub(r"\s+", "", text[:6000]) for text in sources]
    current_title = bool(re.search(r"추가모집|재공모|신규모집", heading)) or (
        bool(re.search(r"모집|공모|신청|접수|입찰", heading))
        and not re.search(
            r"결과|종료|마감|취소|(?:입상작|입상자|수상작|수상자|당선작|당선자)(?:발표|공고|명단)"
            r"|(?:의견|이의)(?:서)?(?:제출|신청|접수)",
            heading,
        )
    )
    if (
        re.search(
            r"(?:포상|표창)(?:후보자|대상자|유공자)?(?:모집|신청|추천|안내|공고|계획|추가|수정|연장)",
            heading,
        )
        and not re.search(
            r"결과|종료|마감|취소|(?:입상작|입상자|수상작|수상자|당선작|당선자)(?:발표|공고|명단)",
            heading,
        )
        and any(
            re.search(r"장관표창|포상(?:대상|목적|계획|훈격|규모)|훈격", text)
            for text in introductions
        )
    ):
        return "AWARD"
    if re.search(r"선정계획|지정.{0,20}(?:모집|공모|신청)", heading) and any(
        re.search(
            r"지정되더라도.{0,25}지원.{0,25}(?:확정되는것은아님|확정되지않)"
            r"|지정신청(?:서)?(?:을|를)?(?:받습니다|접수합니다)|지정을희망하는.{0,20}(?:신청|제출)",
            text,
        )
        for text in introductions
    ):
        return "DESIGNATION_RECRUITMENT"
    affirmative = [
        text for text in introductions if not re.search(r"전년도|지난해|과거|작성예시", text)
    ]
    if (
        not current_title
        and not re.search(r"행정예고|입법예고", heading)
        and re.search(r"규정|규칙|지침|고시", heading)
        and any(
            re.search(
                r"(?:규정|규칙|지침|고시).{0,40}(?:제정|개정)하여고시|(?:제정|개정)(?:하여)?고시합니다"
                r"|(?:개정|제정)[·ㆍ,]?(?:하여)?(?:배포|안내|알려드)",
                text,
            )
            for text in affirmative
        )
    ):
        return "REGULATION"
    recruiting = any(
        re.search(
            r"(?:모집|공모)(?:합니다|한다|하고자|하오니|대상|기간)|(?:신청|접수)(?:기간|기한|방법|대상|하세요|바랍니다)"
            r"|신청(?:을)?받(?:습니다|고있)",
            text,
        )
        for text in affirmative
    )
    if not current_title and not recruiting and re.search(r"승인|허가|처분", heading) and any(
        re.search(
            r"(?:허가|승인)(?:를|을)?취소(?:합니다|하였)|(?:특례|허가)(?:를)?부여한내용"
            r"|허가(?:[(]변경[)])?내용을공고"
            r"|(?:승인|허가|처분)(?:을|를)?(?:하였|되었|하여|하고|하였으므로|합니다)"
            r"|(?:승인|허가취소|취소처분).{0,35}(?:공고합니다|고시합니다|공고하오니|알립니다)",
            text,
        ) for text in affirmative
    ):
        return "ADMINISTRATIVE"
    if re.search(r"설명회(?:개최|참석|참가)", heading) and not re.search(
        r"추가모집|신규모집|참여기업|지원대상모집", heading,
    ) and any(re.search(r"설명회|참석", text) for text in affirmative):
        return "BRIEFING"
    selected = (
        bool(re.search(r"(?:선정|선발|확정)(?:결과)?(?:공고|공개|알림|안내)$", heading))
        and not re.search(r"추가모집|재공모|신규모집", heading)
        and any(re.search(
            r"(?:선정|선발|확정)결과(?:를|을).{0,25}"
            r"(?:공고합니다|공고하였습니다|공개합니다|발표합니다|알려드립니다)", text,
        ) for text in affirmative)
    )
    if (
        (not current_title or selected)
        and not recruiting
        and (
            re.search(r"(?:선정|평가|심사|합격|모집|공모).{0,10}결과", heading)
            or any(
                re.search(
                    r"(?:선정|평가|심사|합격).{0,12}결과(?:를|을).{0,25}(?:공고|알립|안내|발표|통보)"
                    r"|(?:합격자|입상작|입상자|수상작|수상자|당선작|당선자)(?:을|를|은|는)?(?:다음|아래|붙임)?(?:(?:과|와)같이)?(?:발표합니다|공고합니다|알립니다|발표하였습니다|선정하였습니다)",
                    text,
                )
                for text in affirmative
            )
        )
    ):
        return "RESULT"
    return None


@dataclass(frozen=True)
class BusinessTypeValidation:
    assessment: BusinessTypeAssessment | None
    reason: str
    source_index: int | None = None
    notice_kind: str | None = None


@dataclass(frozen=True)
class _Source:
    origin: str
    name: str | None
    raw: str
    text: str
    eligible: bool = True


def _sources(document: AnalysisDocumentRequest) -> list[_Source]:
    body = document.content_text or ""
    result = [_Source("NOTICE_BODY", None, body, _notice_part(body))]
    for file in document.attachments:
        raw = file.extracted_text or ""
        eligible = not _NON_NOTICE.search(file.file_name) or bool(
            re.search(r"공고|모집|안내", file.file_name)
        )
        result.append(_Source("ATTACHMENT", file.file_name, raw, _notice_part(raw), eligible))
    return result


def _quote_error(source: BusinessTypeEvidence, current: list[_Source]) -> str | None:
    matches = [
        item for item in current
        if item.origin == source.origin and item.name == source.attachment_name
    ]
    excerpt = re.sub(r"\s+", "", source.excerpt)
    if not matches:
        return "SOURCE_NOT_FOUND"
    if len(matches) > 1:
        matches = [
            item for item in matches if item.eligible
            and excerpt in re.sub(r"\s+", "", item.text)
        ]
        if len(matches) != 1:
            return "AMBIGUOUS_SOURCE"
    item = matches[0]
    if not item.eligible:
        return "EXCLUDED_SOURCE"
    if not item.raw.strip():
        return "SOURCE_TEXT_UNAVAILABLE"
    if len(excerpt) < 5:
        return "QUOTE_TOO_SHORT"
    if _UNSUPPORTED.search(source.excerpt):
        return "UNSUPPORTED_EVIDENCE"
    if excerpt not in re.sub(r"\s+", "", item.raw):
        return "QUOTE_MISMATCH"
    if excerpt not in re.sub(r"\s+", "", item.text):
        return "EXCLUDED_SOURCE_SECTION"
    return None


def diagnose_business_type(
    assessment: BusinessTypeAssessment | None,
    document: AnalysisDocumentRequest,
) -> BusinessTypeValidation:
    current = _sources(document)
    nature = _notice_kind(document.title, [source.text for source in current if source.eligible])
    if assessment is None and nature:
        return BusinessTypeValidation(None, "NOTICE_" + nature, notice_kind=nature)
    if assessment is None:
        reason = (
            "MODEL_UNCLASSIFIED"
            if any(source.eligible and source.text.strip() for source in current)
            else "NO_USABLE_SOURCE"
        )
        return BusinessTypeValidation(None, reason)
    verified = []
    dropped = None
    for index, source in enumerate(assessment.sources):
        reason = _quote_error(source, current)
        if reason:
            if index == 0:
                return BusinessTypeValidation(None, reason, index)
            if dropped is None:
                dropped = index
        else:
            verified.append(source)
    if nature:
        return BusinessTypeValidation(None, "NOTICE_" + nature, notice_kind=nature)
    if re.search(
        r"수반될가능성|가능성이있어|가능성을시사|유형으로추정",
        re.sub(r"\s+", "", assessment.explanation),
    ):
        return BusinessTypeValidation(None, "SPECULATIVE_CLASSIFICATION")
    if not _supports_activity(assessment.primary_type, assessment.sources[0].excerpt):
        return BusinessTypeValidation(None, "TYPE_ACTIVITY_MISMATCH")
    if dropped is not None:
        # Free-form details may refer to a discarded quotation.
        primary = verified[0].excerpt
        verified_only = assessment.model_copy(update={
            "sources": verified, "details": [],
            "explanation": (
                primary if len(primary) <= 500 else "첫 근거에서 지원 활동을 확인했습니다."
            ),
        })
        return BusinessTypeValidation(verified_only, "VALIDATED_PRIMARY", dropped)
    return BusinessTypeValidation(assessment, "VALIDATED")


def reviewed_business_type(
    assessment: BusinessTypeAssessment | None,
    document: AnalysisDocumentRequest,
) -> tuple[BusinessTypeAssessment | None, BusinessTypeReview]:
    result = diagnose_business_type(assessment, document)
    logger.info(
        "Business type validation. detection_id=%s version_id=%s reason=%s "
        "type_code=%s source_index=%s attachment_count=%s empty_attachment_count=%s",
        document.detection_id,
        document.version_id,
        result.reason,
        assessment.primary_type.value if assessment else None,
        result.source_index,
        len(document.attachments),
        sum(not (file.extracted_text or "").strip() for file in document.attachments),
    )
    return result.assessment, BusinessTypeReview(
        validator_version=VALIDATOR_VERSION,
        candidate_type=assessment.primary_type if assessment else None,
        reason=result.reason,
        source_index=result.source_index,
        notice_kind=result.notice_kind,
    )


def validated_business_type(
    assessment: BusinessTypeAssessment | None,
    document: AnalysisDocumentRequest,
) -> BusinessTypeAssessment | None:
    return reviewed_business_type(assessment, document)[0]
