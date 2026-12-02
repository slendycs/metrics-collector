from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from models import LogLevel


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')

    worker_id: int = Field(ge=1)
    priority: int = Field(ge=1)
    mean_service_time: float = Field(gt=0)
    anomaly_prob: float = Field(ge=0.0, le=1.0)
    dispatcher_url: str
    worker_url: str
    db_url: str = ''
    pagerduty_url: str = ''
    log_level: LogLevel = LogLevel.INFO
    uvicorn_host: str = '0.0.0.0'
    uvicorn_port: int = Field(default=8002, ge=1, le=65535)


settings = Settings()  # type: ignore
