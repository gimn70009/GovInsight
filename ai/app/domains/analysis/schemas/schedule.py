"""Intake and amendment deadlines established by the analysis workflow."""

from datetime import date, time
from typing import Literal

from pydantic import ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

from app.core.schemas import CamelCaseModel

EARLY_WARNING = "예산 소진 시 조기 마감될 수 있습니다."


def format_date(day: date, clock: time | None) -> str:
    text = f"{day.year}년 {day.month}월 {day.day}일"
    if clock:
        text += f" {clock.hour}시"
        if clock.minute or clock.second:
            text += f" {clock.minute}분"
        if clock.second:
            text += f" {clock.second}초"
    return text


class ApplicationSchedule(CamelCaseModel):
    model_config = ConfigDict(frozen=True)
    status: Literal["UNKNOWN", "UPCOMING", "OPEN", "DEADLINE_ONLY", "CLOSED"]
    start: date | None = Field(None, alias="startDate")
    opening: time | None = Field(None, alias="startTime")
    end: date | None = Field(None, alias="endDate")
    closing: time | None = Field(None, alias="endTime")
    edit_deadline_date: date | None = None
    edit_deadline_time: time | None = None
    requires_prior_save: bool = False
    early: bool = Field(False, alias="earlyClosurePossible")
    # A display label for the selected intake only. No change to the callback contract.
    track: SkipJsonSchema[str] = Field("", exclude=True)

    @property
    def end_text(self) -> str:
        return format_date(self.end, self.closing) if self.end else ""

    @property
    def start_text(self) -> str:
        return format_date(self.start, self.opening) if self.start else ""

    @property
    def notice(self) -> str:
        if self.track:
            if self.status == "CLOSED":
                return f"‘{self.track}’ 신청은 {self.end_text}에 마감됐습니다."
            return f"‘{self.track}’ 신청 마감은 {self.end_text}입니다."
        if self.status == "UPCOMING":
            return (
                "분석일 기준 접수 시작 전입니다. "
                f"신청 기간은 {self.start_text}부터 {self.end_text}까지입니다."
            )
        if self.status == "OPEN":
            return f"분석일 기준 접수 기간 중이며 신청 마감은 {self.end_text}입니다."
        if self.status == "CLOSED":
            return f"신청은 {self.end_text}에 마감되어 분석일 기준으로 접수가 끝났습니다."
        if self.early and self.end:
            return f"신청 마감은 {self.end_text}입니다. {EARLY_WARNING}"
        if self.end:
            return f"공고에 명시된 신청 마감은 {self.end_text}입니다."
        return "공고에서 신규 신청 기간을 하나로 특정하기 어렵습니다."
