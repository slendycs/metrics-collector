from collections import deque
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock

import pytest

from buffer import Buffer
from dispatcher.manager import WorkerManager
from dispatcher.worker import WorkerClient
from models import Bid, Metrics, TakeResult
from models.enums import ServerTypes


class FakeBuffer(Buffer):
    """Буфер-заглушка с настраиваемой очередью заявок и ошибками."""

    def __init__(
        self,
        take_results: list[TakeResult] | None = None,
        pull_error: Exception | None = None,
        requeue_result: bool = True,
        requeue_error: Exception | None = None,
        ping_error: Exception | None = None,
    ) -> None:
        self.take_results = deque(take_results or [])
        self.pull_error = pull_error
        self.requeue_result = requeue_result
        self.requeue_error = requeue_error
        self.ping_error = ping_error
        self.pull_calls = 0
        self.requeue_calls: list[Bid] = []
        self.subscribe_calls: list[Any] = []
        self.ping_calls = 0
        self.aclose_calls = 0

    async def put(self, bid: Bid, seq: int):
        raise NotImplementedError

    async def pull(self) -> TakeResult | None:
        self.pull_calls += 1
        if self.pull_error is not None:
            raise self.pull_error
        return self.take_results.popleft() if self.take_results else None

    async def requeue(self, bid: Bid) -> bool:
        self.requeue_calls.append(bid)
        if self.requeue_error is not None:
            raise self.requeue_error
        return self.requeue_result

    async def subscribe(self, callback) -> None:
        self.subscribe_calls.append(callback)

    async def ping(self) -> None:
        self.ping_calls += 1
        if self.ping_error is not None:
            raise self.ping_error

    async def aclose(self) -> None:
        self.aclose_calls += 1


class FakeStatsClient:
    """Клиент статистики-заглушка, записывающий события диспетчера."""

    def __init__(
        self,
        status_error: Exception | None = None,
        reject_error: Exception | None = None,
    ) -> None:
        self.status_error = status_error
        self.reject_error = reject_error
        self.status_calls: list[dict[str, Any]] = []
        self.reject_calls: list[Bid] = []

    async def send_task_status(self, **kwargs) -> None:
        self.status_calls.append(kwargs)
        if self.status_error is not None:
            raise self.status_error

    async def send_reject(self, bid: Bid) -> None:
        self.reject_calls.append(bid)
        if self.reject_error is not None:
            raise self.reject_error


@pytest.fixture
def metrics_factory():
    """Создаёт Metrics с переопределяемыми полями."""

    def factory(**overrides: Any) -> Metrics:
        values: dict[str, Any] = {
            "cpu_load": 12.5,
            "ram_load": 43.2,
            "disk_read": 1024,
            "disk_write": 512,
            "load_average": [0.1, 0.2, 0.3],
            "timestamp": datetime(2026, 1, 1, 12, 0, 0),
        }
        values.update(overrides)
        return Metrics(**values)

    return factory


@pytest.fixture
def bid_factory(metrics_factory):
    """Создаёт Bid с переопределяемыми полями."""

    def factory(**overrides: Any) -> Bid:
        values: dict[str, Any] = {
            "source_name": "agent-1",
            "source_type": ServerTypes.TEST,
            "time_in": datetime(2026, 1, 1, 12, 0, 0),
            "stats": metrics_factory(),
            "id": None,
        }
        values.update(overrides)
        return Bid(**values)

    return factory


@pytest.fixture
def take_result_factory(bid_factory):
    """Создаёт TakeResult с заявкой и слотом."""

    def factory(slot: int = 1, **overrides: Any) -> TakeResult:
        values: dict[str, Any] = {"source_name": "agent-1", "id": 1}
        values.update(overrides)
        return TakeResult(bid=bid_factory(**values), slot=slot)

    return factory


@pytest.fixture
def fake_buffer():
    return FakeBuffer()


@pytest.fixture
def fake_stats_client():
    return FakeStatsClient()


@pytest.fixture
def manager_factory(fake_buffer, fake_stats_client):
    """Создаёт WorkerManager с заглушками буфера и статистики."""

    def factory(
        buffer: Buffer | None = None,
        stats_client: FakeStatsClient | None = None,
        watchdog_interval: float = 5.0,
        task_timeout: float = 60.0,
    ) -> WorkerManager:
        return WorkerManager(
            buffer=buffer if buffer is not None else fake_buffer,
            stats_client=stats_client if stats_client is not None else fake_stats_client,
            watchdog_interval=watchdog_interval,
            task_timeout=task_timeout,
        )

    return factory


@pytest.fixture
def worker_factory():
    """Создаёт WorkerClient с подменённым push."""

    def factory(
        worker_id: int = 1,
        url: str = "http://worker.test",
        priority: int = 1,
        push_result: bool = True,
        push_error: Exception | None = None,
    ) -> WorkerClient:
        worker = WorkerClient(worker_id=worker_id, url=url, priority=priority)
        worker.push = AsyncMock(return_value=push_result, side_effect=push_error)
        return worker

    return factory
