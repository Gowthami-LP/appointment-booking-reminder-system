from pydantic import BaseModel, EmailStr, Field, field_validator


def _clean_non_empty(value: str, min_len: int) -> str:
    cleaned = value.strip()
    if len(cleaned) < min_len:
        raise ValueError(f"Must be at least {min_len} non-whitespace characters")
    return cleaned


class DoctorCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    specialization: str = Field(min_length=2, max_length=100)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=20)
    consultation_fee: float = Field(ge=0)

    @field_validator("name", "specialization")
    @classmethod
    def validate_text_fields(cls, value: str) -> str:
        return _clean_non_empty(value, 2)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        return _clean_non_empty(value, 7)


class DoctorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    specialization: str | None = Field(default=None, min_length=2, max_length=100)
    phone: str | None = Field(default=None, min_length=7, max_length=20)
    consultation_fee: float | None = Field(default=None, ge=0)
    is_active: bool | None = None

    @field_validator("name", "specialization")
    @classmethod
    def validate_optional_text_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_non_empty(value, 2)

    @field_validator("phone")
    @classmethod
    def validate_optional_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_non_empty(value, 7)
