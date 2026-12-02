from typing import TYPE_CHECKING

from fastapi import Request

from .config import settings

if TYPE_CHECKING:
    from worker.worker import Worker


def get_worker(request: Request) -> 'Worker':
    """FastAPI-зависимость: отдаёт воркер, созданный в lifespan"""
    return request.app.state.worker


def create_worker() -> 'Worker':
    """Создаёт воркер и его клиентов из настроек"""
    from worker.anomaly import AnomalyDetector
    from worker.clients.alerts import AlertClient
    from worker.clients.timeseries import TimeSeriesDbClient
    from worker.worker import Worker

    return Worker(
        worker_id=settings.worker_id,
        priority=settings.priority,
        mean_service_time=settings.mean_service_time,
        service_mode=settings.service_mode,
        dispatcher_url=settings.dispatcher_url,
        worker_url=settings.worker_url,
        db_client=TimeSeriesDbClient(
            settings.db_url,
            token=settings.influx_token,
            org=settings.influx_org,
            bucket=settings.influx_bucket,
        ),
        alerts_client=AlertClient(
            settings.pagerduty_url,
            routing_key=settings.pagerduty_routing_key,
            source=settings.pagerduty_source,
        ),
        detector=AnomalyDetector(
            mode=settings.anomaly_mode,
            probability=settings.anomaly_prob,
            cpu_threshold=settings.anomaly_cpu_threshold,
            ram_threshold=settings.anomaly_ram_threshold,
            sigma=settings.anomaly_sigma,
            window=settings.anomaly_window,
            min_samples=settings.anomaly_min_samples,
        ),
    )
