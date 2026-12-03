from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from models import LogLevel

from worker.enums import AnomalyMode, ServiceMode


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')

    worker_id: int = Field(ge=1)
    priority: int = Field(ge=1)
    mean_service_time: float = Field(gt=0)
    service_mode: ServiceMode = ServiceMode.EMULATED
    dispatcher_url: str
    worker_url: str

    anomaly_mode: AnomalyMode = AnomalyMode.PROBABILISTIC
    anomaly_prob: float = Field(default=0.05, ge=0.0, le=1.0)
    anomaly_cpu_threshold: float = Field(default=90.0, ge=0.0)
    anomaly_ram_threshold: float = Field(default=90.0, ge=0.0)
    anomaly_sigma: float = Field(default=3.0, gt=0.0)
    anomaly_window: int = Field(default=20, ge=1)
    anomaly_min_samples: int = Field(default=5, ge=1)

    db_url: str = ''
    influx_token: str = ''
    influx_org: str = ''
    influx_bucket: str = 'metrics'

    pagerduty_url: str = ''
    pagerduty_routing_key: str = ''
    pagerduty_source: str = 'metrics-collector'

    register_interval: float = Field(default=10.0, gt=0.0)
    log_level: LogLevel = LogLevel.INFO
    uvicorn_host: str = '0.0.0.0'
    uvicorn_port: int = Field(default=8002, ge=1, le=65535)


settings = Settings()  # type: ignore
