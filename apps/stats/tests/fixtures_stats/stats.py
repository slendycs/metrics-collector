"""Общие фикстуры для тестов сервиса статистики.

Фикстуры намеренно импортируют исходные модули `stats` внутри себя, чтобы
conftest успел выставить переменные окружения до создания `Settings`.
"""

from typing import Optional

import httpx
import pytest
import pytest_asyncio

from models import ServerTypes
from stats.collector import StatsCollector
from stats.models import (
    SimulationConfig,
    SimulationSourceConfig,
    SimulationWorkerConfig,
)
from stats.simulation import Simulation


@pytest.fixture
def collector() -> StatsCollector:
    """Пустой сборщик статистики с параметрами точности по умолчанию."""
    return StatsCollector()


@pytest.fixture
def simulation_config() -> SimulationConfig:
    """Небольшая детерминированная конфигурация имитационной модели."""
    return SimulationConfig(
        sources=[
            SimulationSourceConfig(
                name="src",
                source_type=ServerTypes.TEST,
                interval_min=1.0,
                interval_max=2.0,
            )
        ],
        workers=[
            SimulationWorkerConfig(
                worker_id=1,
                priority=1,
                mean_service_time=2.0,
            )
        ],
        buffer_capacity=2,
    )


@pytest.fixture
def simulation(collector: StatsCollector) -> Simulation:
    """Симуляция без конфигурации, использующая общий сборщик статистики."""
    return Simulation(config=None, collector=collector)


@pytest_asyncio.fixture
async def app():
    """ASGI-приложение с запущенным lifespan и свежим состоянием на каждый тест."""
    from stats.main import app as fastapi_app

    async with fastapi_app.router.lifespan_context(fastapi_app):
        yield fastapi_app
    fastapi_app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client(app) -> httpx.AsyncClient:
    """Асинхронный HTTP-клиент поверх ASGI-транспорта."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://stats.test"
    ) as http_client:
        yield http_client


@pytest.fixture
def metrics_payload() -> dict:
    """Сериализованный пакет метрик для тела заявки."""
    return {
        "cpu_load": 12.5,
        "ram_load": 43.2,
        "disk_read": 1024,
        "disk_write": 512,
        "load_average": [0.1, 0.2, 0.3],
        "timestamp": "2026-01-01T12:00:00",
    }


@pytest.fixture
def worker_bid_payload(metrics_payload: dict) -> dict:
    """Сериализованный WorkerBidDTO с заявкой источника."""
    return {
        "source_name": "agent-1",
        "source_type": ServerTypes.TEST.value,
        "time_in": "2026-01-01T12:00:00",
        "stats": metrics_payload,
        "id": 42,
    }


@pytest.fixture
def intake_payload() -> dict:
    """Тело события постановки заявки в буфер (PutResultDTO)."""
    return {
        "accepted": True,
        "bid_id": 42,
        "seq": 7,
        "source_name": "agent-1",
        "source_type": ServerTypes.TEST.value,
        "slot": 0,
    }


@pytest.fixture
def task_status_payload_factory(worker_bid_payload: dict):
    """Собирает тело /task-status с произвольным статусом и длительностью."""

    def factory(
        status: str = "taken",
        duration: float = 1.5,
        worker_id: int = 1,
        slot: Optional[int] = 0,
        at: str = "2026-01-01T12:00:01",
    ) -> dict:
        return {
            "bid": worker_bid_payload,
            "status": status,
            "worker_id": worker_id,
            "slot": slot,
            "duration": duration,
            "at": at,
        }

    return factory
