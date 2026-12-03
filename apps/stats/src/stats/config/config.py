from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from models import LogLevel


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')

    log_level: LogLevel = LogLevel.INFO
    uvicorn_host: str = '0.0.0.0'
    uvicorn_port: int = Field(default=7000, ge=1, le=65535)

    precision_confidence: float = Field(default=1.643, gt=0.0)
    precision_delta: float = Field(default=0.1, gt=0.0, lt=1.0)
    default_buffer_capacity: int = Field(default=15, ge=1)
    dispatcher_url: str = ''


settings = Settings()  # type: ignore
