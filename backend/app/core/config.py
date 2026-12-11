from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Singleton application configuration."""

    app_name: str = "University Event Management System (UEMS)"
    app_version: str = "3.2.0"
    database_url: str = "sqlite:///./uems.db"
    rabbitmq_url: str = ""  # Set e.g. amqp://guest:guest@localhost:5672/ for RabbitMQ
    jwt_secret: str = "uems-dev-jwt-secret-change-in-prod"
    qr_hmac_secret: str = "uems-dev-qr-secret-change-in-prod"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24
    university_email_domain: str = "university.edu"
    waitlist_offer_minutes: int = 120  # 2 hours default (SRS FR-07.02)
    checkin_window_before_minutes: int = 30
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache
def get_settings() -> Settings:
    return Settings()
