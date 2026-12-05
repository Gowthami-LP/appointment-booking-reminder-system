from datetime import date

from pydantic import BaseModel, Field, field_validator

from app.services.time_service import parse_clock


class AppointmentCreate(BaseModel):
    doctor_id: str = Field(min_length=1)
    appointment_date: date
    start_time: str
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("doctor_id")
    @classmethod
    def validate_doctor_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("doctor_id cannot be blank")
        return cleaned

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must be at least 3 non-whitespace characters")
        return cleaned

    @field_validator("start_time")
    @classmethod
    def validate_start_time(cls, value: str) -> str:
        parse_clock(value)
        return value


class RescheduleRequest(BaseModel):
    appointment_date: date
    start_time: str

    @field_validator("start_time")
    @classmethod
    def validate_start_time(cls, value: str) -> str:
        parse_clock(value)
        return value
