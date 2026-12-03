from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest

from models import ServerTypes
from stats.collector import StatsCollector
from stats.config import get_collector, settings


@contextmanager
def _patched_async_client(payload=None, error=None):
    """Подменяет httpx.AsyncClient фейковым клиентом с async context manager."""
    with allure.step("Подменить httpx.AsyncClient фейковым клиентом"):
        client_instance = MagicMock()
        if error is not None:
            client_instance.get = AsyncMock(side_effect=error)
        else:
            fake_response = MagicMock()
            fake_response.raise_for_status = MagicMock()
            fake_response.json = MagicMock(return_value=payload)
            client_instance.get = AsyncMock(return_value=fake_response)
        client_instance.__aenter__ = AsyncMock(return_value=client_instance)
        client_instance.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "stats.routes.live.httpx.AsyncClient",
            MagicMock(return_value=client_instance),
        ):
            yield client_instance


class TestLiveRoutes:
    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /live/workers без DISPATCHER_URL сообщает о неконфигурированности [INTEGRATION]")
    async def test_workers_without_dispatcher_configured(self, client, monkeypatch):
        with allure.step("Убедиться, что адрес ДВ не задан"):
            monkeypatch.setattr(settings, "dispatcher_url", "")

        with allure.step("Запросить GET /live/workers через ASGI"):
            response = await client.get("/live/workers")

        with allure.step("Проверить недоступность воркеров и причину"):
            assert response.status_code == 200
            body = response.json()
            assert body["available"] is False
            assert body["workers"] == []
            assert "DISPATCHER_URL" in body["error"]

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /live/state без DISPATCHER_URL отдаёт снимок с недоступными воркерами [INTEGRATION]")
    async def test_state_without_dispatcher_configured(
        self, app, client, collector: StatsCollector, monkeypatch
    ):
        with allure.step("Подменить сборщик и очистить адрес ДВ"):
            app.dependency_overrides[get_collector] = lambda: collector
            monkeypatch.setattr(settings, "dispatcher_url", "")

        with allure.step("Запросить GET /live/state через ASGI"):
            response = await client.get("/live/state")

        with allure.step("Проверить сводку, вместимость буфера и точность"):
            assert response.status_code == 200
            body = response.json()
            assert body["workers"]["available"] is False
            assert body["buffer_capacity"] == settings.default_buffer_capacity
            assert body["in_system"] >= 0
            assert body["precision"]["confidence"] == pytest.approx(
                settings.precision_confidence
            )

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /live/workers парсит успешный ответ ДВ [INTEGRATION]")
    async def test_workers_success_parses_list(self, client, monkeypatch):
        with allure.step("Задать адрес ДВ"):
            monkeypatch.setattr(settings, "dispatcher_url", "http://dispatcher.test/")

        payload = [
            {
                "worker_id": 1,
                "url": "http://worker-1",
                "priority": 2,
                "status": "idle",
            },
            {
                "worker_id": 2,
                "status": "busy",
                "current_bid_id": 7,
                "started_at": "2026-01-01T12:00:00",
            },
        ]
        with _patched_async_client(payload=payload) as fake_client:
            with allure.step("Запросить GET /live/workers через ASGI"):
                response = await client.get("/live/workers")

        with allure.step("Проверить запрос к ДВ и разобранный список воркеров"):
            fake_client.get.assert_awaited_once_with(
                "http://dispatcher.test/workers"
            )
            assert response.status_code == 200
            body = response.json()
            assert body["available"] is True
            assert body["error"] is None
            assert [worker["worker_id"] for worker in body["workers"]] == [1, 2]
            assert body["workers"][0]["priority"] == 2
            assert body["workers"][1]["current_bid_id"] == 7

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /live/workers при ошибке httpx возвращает недоступность [INTEGRATION]")
    async def test_workers_httpx_error_is_caught(self, client, monkeypatch):
        with allure.step("Задать адрес ДВ"):
            monkeypatch.setattr(settings, "dispatcher_url", "http://dispatcher.test")

        with _patched_async_client(error=httpx.ConnectError("connection failed")):
            with allure.step("Запросить GET /live/workers через ASGI"):
                response = await client.get("/live/workers")

        with allure.step("Проверить недоступность и непустую ошибку"):
            assert response.status_code == 200
            body = response.json()
            assert body["available"] is False
            assert body["workers"] == []
            assert body["error"]

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /live/state считает in_system по сводке сборщика [INTEGRATION]")
    async def test_state_computes_in_system(
        self, app, client, collector: StatsCollector, monkeypatch
    ):
        with allure.step("Подменить сборщик и записать три постановки и одно завершение"):
            app.dependency_overrides[get_collector] = lambda: collector
            for bid_id in range(3):
                collector.record_intake(
                    bid_id,
                    bid_id,
                    "agent-1",
                    ServerTypes.TEST,
                    True,
                    0,
                    at=float(bid_id),
                )
            collector.record_done(
                0, "agent-1", ServerTypes.TEST, worker_id=1, service=1.0, at=3.0
            )
            monkeypatch.setattr(settings, "dispatcher_url", "")

        with allure.step("Запросить GET /live/state через ASGI"):
            response = await client.get("/live/state")

        with allure.step("Проверить in_system = generated - rejected - served"):
            assert response.status_code == 200
            body = response.json()
            assert body["summary"]["generated"] == 3
            assert body["summary"]["rejected"] == 0
            assert body["summary"]["sources"][0]["served"] == 1
            assert body["in_system"] == 2