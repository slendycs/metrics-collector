import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import pytest

from models import Bid, Metrics
from models.enums import ServerTypes
from worker.anomaly import AnomalyDetector
from worker.enums import AnomalyMode, ServiceMode
from worker.worker import Worker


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
def fake_db_client():
    """Клиент БД временных рядов с мок-записью."""
    db = MagicMock()
    db.write = AsyncMock()
    return db


@pytest.fixture
def fake_alert_client():
    """Клиент PagerDuty с мок-созданием инцидента."""
    alerts = MagicMock()
    alerts.create_incident = AsyncMock(return_value="metrics-1")
    return alerts


@pytest.fixture
def fake_detector():
    """Детектор аномалий, по умолчанию не находящий аномалию."""
    detector = MagicMock()
    detector.check = MagicMock(return_value=None)
    return detector


@pytest.fixture
def detector_factory():
    """Создаёт реальный AnomalyDetector с переопределяемыми параметрами."""

    def factory(
        mode: AnomalyMode = AnomalyMode.THRESHOLD,
        probability: float = 0.05,
        cpu_threshold: float = 90.0,
        ram_threshold: float = 90.0,
        sigma: float = 3.0,
        window: int = 20,
        min_samples: int = 5,
    ) -> AnomalyDetector:
        return AnomalyDetector(
            mode=mode,
            probability=probability,
            cpu_threshold=cpu_threshold,
            ram_threshold=ram_threshold,
            sigma=sigma,
            window=window,
            min_samples=min_samples,
        )

    return factory


@pytest.fixture
def worker_factory(fake_db_client, fake_alert_client, fake_detector):
    """Создаёт Worker с заглушками клиентов БД, алертов и детектора."""

    def factory(
        db_client: Any | None = None,
        alerts_client: Any | None = None,
        detector: Any | None = None,
        worker_id: int = 1,
        priority: int = 1,
        mean_service_time: float = 1.0,
        service_mode: ServiceMode = ServiceMode.EMULATED,
        dispatcher_url: str = "http://dispatcher.test",
        worker_url: str = "http://worker.test",
    ) -> Worker:
        return Worker(
            worker_id=worker_id,
            priority=priority,
            mean_service_time=mean_service_time,
            service_mode=service_mode,
            dispatcher_url=dispatcher_url,
            worker_url=worker_url,
            db_client=db_client if db_client is not None else fake_db_client,
            alerts_client=(
                alerts_client if alerts_client is not None else fake_alert_client
            ),
            detector=detector if detector is not None else fake_detector,
        )

    return factory


class _TestServer(ThreadingHTTPServer):
    """ThreadingHTTPServer, записывающий полученные запросы."""

    requests: list[dict[str, object]] = []
    response_status: int = 200


class _RecordingHandler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802 - требуется BaseHTTPRequestHandler
        length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(length)
        body_text = raw_body.decode("utf-8") if raw_body else ""
        json_payload: object = None
        if raw_body and "json" in self.headers.get("Content-Type", ""):
            try:
                json_payload = json.loads(raw_body)
            except ValueError:
                json_payload = None
        server = cast(_TestServer, self.server)
        server.requests.append(
            {
                "path": self.path,
                "headers": dict(self.headers),
                "body": body_text,
                "json": json_payload,
            }
        )
        self.send_response(server.response_status)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, format, *args):  # noqa: A002 - требуется сигнатура
        pass


@pytest.fixture
def http_server():
    """Поднимает реальный локальный HTTP-сервер и отдаёт полученные запросы."""
    server = _TestServer(("127.0.0.1", 0), _RecordingHandler)
    server.requests = []
    server.response_status = 200
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
