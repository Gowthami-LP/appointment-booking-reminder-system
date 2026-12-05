from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Appointment Booking & Reminder System"
    app_env: str = "development"
    debug: bool = True
    cors_origins: str = (
        "http://localhost:8000,http://127.0.0.1:8000,"
        "http://localhost:8011,http://127.0.0.1:8011,"
        "http://localhost:8012,http://127.0.0.1:8012,"
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4200,http://127.0.0.1:4200"
    )
    app_timezone: str = "Asia/Kolkata"
    mongodb_url: str = "mongodb://localhost:27017"
    database_name: str = "appointment_db"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    jwt_secret_key: str = "local-development-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=30, gt=0)
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("app_timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid timezone: {value}") from exc
        return value

    @model_validator(mode="after")
    def validate_production_secret(self):
        insecure_defaults = {
            "local-development-secret-change-me",
            "CHANGE_ME_TO_A_LONG_RANDOM_SECRET",
        }
        if self.app_env.lower() == "production" and (
            self.jwt_secret_key in insecure_defaults or len(self.jwt_secret_key) < 32
        ):
            raise ValueError(
                "Production environment requires a strong JWT_SECRET_KEY (at least 32 characters)"
            )
        return self


settings = Settings()
