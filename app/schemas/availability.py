from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field, field_validator, model_validator

from app.services.time_service import parse_clock


class AvailabilityCreate(BaseModel):
    doctor_id: str = Field(min_length=1)
    weekday: int = Field(ge=0, le=6, description="Monday=0, Sunday=6")
    start_time: str
    end_time: str
    slot_duration_minutes: int = Field(default=30, ge=5, le=240)

    @field_validator("doctor_id")
    @classmethod
    def validate_doctor_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("doctor_id cannot be blank")
        return cleaned

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_time(cls, value: str) -> str:
        parse_clock(value)
        return value

    @model_validator(mode="after")
    def validate_time_range(self):
        start_t = parse_clock(self.start_time)
        end_t = parse_clock(self.end_time)
        if start_t >= end_t:
            raise ValueError("Start time must be before end time")
        ref_day = date(2000, 1, 1)
        span = datetime.combine(ref_day, end_t) - datetime.combine(ref_day, start_t)
        if span < timedelta(minutes=self.slot_duration_minutes):
            raise ValueError("Availability window must fit at least one slot")
        return self
