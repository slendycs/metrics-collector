from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest

from dispatcher.stats import DispatcherStatsClient
from models import WorkerBidDTO


def _mock_http_client(response):
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=response)
    return client


class TestDispatcherStatsClient:
    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("send_task_status отправляет событие заявки на /task-status [UNIT]")
    async def test_send_task_status_payload(self, bid_factory):
        with allure.step("Подготовить заявку, время и успешный ответ"):
            bid = bid_factory(id=5)
            at = datetime(2026, 3, 1, 10, 30, 15)
            response = MagicMock()
            client = _mock_http_client(response)

        with allure.step("Отправить статус задачи"):
            with patch(
                "dispatcher.stats.AsyncClient", return_value=client
            ) as client_cls:
                stats = DispatcherStatsClient("http://stats.test")
                await stats.send_task_status(
                    bid=bid,
                    status="taken",
                    worker_id=2,
                    slot=3,
                    duration=1.25,
                    at=at,
                )

        with allure.step("Проверить создание клиента с таймаутом 5 секунд"):
            client_cls.assert_called_once_with(timeout=5.0)

        with allure.step("Проверить URL и payload события"):
            client.post.assert_awaited_once_with(
                "http://stats.test/task-status",
                json={
                    "bid": WorkerBidDTO.model_validate(bid).model_dump(mode="json"),
                    "status": "taken",
                    "worker_id": 2,
                    "slot": 3,
                    "duration": 1.25,
                    "at": at.isoformat(),
                },
            )

        with allure.step("Проверить наличие глобального id в payload заявки"):
            payload = client.post.call_args.kwargs["json"]
            assert payload["bid"]["id"] == 5

        with allure.step("Проверить проверку кода ответа"):
            response.raise_for_status.assert_called_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("send_task_status убирает завершающий слеш из базового URL [UNIT]")
    async def test_send_task_status_strips_trailing_slash(self, bid_factory):
        with allure.step("Подготовить клиент статистики с завершающим слешем"):
            response = MagicMock()
            client = _mock_http_client(response)
            stats = DispatcherStatsClient("http://stats.test/")

        with allure.step("Отправить статус задачи"):
            with patch("dispatcher.stats.AsyncClient", return_value=client):
                await stats.send_task_status(
                    bid=bid_factory(id=5),
                    status="done",
                    worker_id=1,
                    slot=None,
                    duration=0.5,
                    at=datetime(2026, 3, 1, 10, 30),
                )

        with allure.step("Проверить URL без двойного слеша"):
            assert client.post.call_args.args[0] == "http://stats.test/task-status"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("send_reject отправляет заявку на /webhooks/reject [UNIT]")
    async def test_send_reject_payload(self, bid_factory):
        with allure.step("Подготовить заявку и успешный ответ"):
            bid = bid_factory(id=9)
            response = MagicMock()
            client = _mock_http_client(response)

        with allure.step("Отправить отказ"):
            with patch("dispatcher.stats.AsyncClient", return_value=client):
                stats = DispatcherStatsClient("http://stats.test")
                await stats.send_reject(bid)

        with allure.step("Проверить URL и payload отказа"):
            client.post.assert_awaited_once_with(
                "http://stats.test/webhooks/reject",
                json={"bid": WorkerBidDTO.model_validate(bid).model_dump(mode="json")},
            )

        with allure.step("Проверить наличие глобального id в payload отказа"):
            payload = client.post.call_args.kwargs["json"]
            assert payload["bid"]["id"] == 9

        with allure.step("Проверить проверку кода ответа"):
            response.raise_for_status.assert_called_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("send_task_status пробрасывает HTTPError от сервера [UNIT]")
    async def test_send_task_status_propagates_http_error(self, bid_factory):
        with allure.step("Подготовить ответ, падающий raise_for_status"):
            response = MagicMock()
            response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "500 Server Error",
                request=httpx.Request("POST", "http://stats.test/task-status"),
                response=httpx.Response(500),
            )
            client = _mock_http_client(response)
            bid = bid_factory(id=5)

        with allure.step("Отправить статус и ожидать HTTPError"):
            with patch("dispatcher.stats.AsyncClient", return_value=client):
                stats = DispatcherStatsClient("http://stats.test")
                with pytest.raises(httpx.HTTPError):
                    await stats.send_task_status(
                        bid=bid,
                        status="done",
                        worker_id=1,
                        slot=1,
                        duration=0.1,
                        at=datetime(2026, 3, 1, 10, 30),
                    )
