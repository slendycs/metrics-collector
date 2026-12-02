import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import pytest

from models import Bid, Metrics
from models.enums import ServerTypes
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
    alerts.create_incident = AsyncMock(return_value="incident-1")
    return alerts


@pytest.fixture
def worker_factory(fake_db_client, fake_alert_client):
    """Создаёт Worker с заглушками клиентов БД и алертов."""

    def factory(
        db_client: Any | None = None,
        alerts_client: Any | None = None,
        worker_id: int = 1,
        priority: int = 1,
        mean_service_time: float = 1.0,
        anomaly_prob: float = 0.0,
        dispatcher_url: str = "http://dispatcher.test",
        worker_url: str = "http://worker.test",
    ) -> Worker:
        return Worker(
            worker_id=worker_id,
            priority=priority,
            mean_service_time=mean_service_time,
            anomaly_prob=anomaly_prob,
            dispatcher_url=dispatcher_url,
            worker_url=worker_url,
            db_client=db_client if db_client is not None else fake_db_client,
            alerts_client=(
                alerts_client if alerts_client is not None else fake_alert_client
            ),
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
        server = cast(_TestServer, self.server)
        server.requests.append(
            {
                "path": self.path,
                "headers": dict(self.headers),
                "json": json.loads(raw_body) if raw_body else None,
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
