from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest

from models import WorkerBidDTO
from worker.clients.timeseries import TimeSeriesDbClient


def _mock_http_client(response):
    """Собирает мок AsyncClient, поддерживающий async with и post."""
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=response)
    return client


class TestTimeSeriesDbClient:
    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write при пустом db_url не выполняет HTTP-запрос [UNIT]")
    async def test_write_skips_http_when_url_empty(self, bid_factory):
        with allure.step("Создать клиент с пустым db_url"):
            db = TimeSeriesDbClient("")

        with allure.step("Вызвать write и проверить отсутствие HTTP"):
            with patch("worker.clients.timeseries.AsyncClient") as client_cls:
                await db.write(bid_factory(id=3))

        with allure.step("Проверить, что AsyncClient не создавался"):
            client_cls.assert_not_called()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write отправляет WorkerBidDTO на /write и проверяет ответ [UNIT]")
    async def test_write_sends_payload(self, bid_factory):
        with allure.step("Подготовить заявку и успешный ответ"):
            bid = bid_factory(id=8)
            response = MagicMock()
            client = _mock_http_client(response)

        with allure.step("Записать заявку в БД"):
            with patch(
                "worker.clients.timeseries.AsyncClient", return_value=client
            ) as client_cls:
                db = TimeSeriesDbClient("http://db.test")
                await db.write(bid)

        with allure.step("Проверить создание клиента с таймаутом 5 секунд"):
            client_cls.assert_called_once_with(timeout=5.0)

        with allure.step("Проверить URL и payload запроса"):
            client.post.assert_awaited_once_with(
                "http://db.test/write",
                json=WorkerBidDTO.model_validate(bid).model_dump(mode="json"),
            )

        with allure.step("Проверить наличие id в payload"):
            assert client.post.call_args.kwargs["json"]["id"] == 8

        with allure.step("Проверить проверку кода ответа"):
            response.raise_for_status.assert_called_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write убирает завершающий слеш из db_url [UNIT]")
    async def test_write_strips_trailing_slash(self, bid_factory):
        with allure.step("Подготовить клиент с завершающим слешем"):
            response = MagicMock()
            client = _mock_http_client(response)

        with allure.step("Записать заявку"):
            with patch("worker.clients.timeseries.AsyncClient", return_value=client):
                db = TimeSeriesDbClient("http://db.test/")
                await db.write(bid_factory(id=1))

        with allure.step("Проверить URL без двойного слеша"):
            assert client.post.call_args.args[0] == "http://db.test/write"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write пробрасывает HTTPError от БД [UNIT]")
    async def test_write_propagates_http_error(self, bid_factory):
        with allure.step("Подготовить ответ, падающий raise_for_status"):
            response = MagicMock()
            response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "500 Server Error",
                request=httpx.Request("POST", "http://db.test/write"),
                response=httpx.Response(500),
            )
            client = _mock_http_client(response)

        with allure.step("Вызвать write и ожидать HTTPError"):
            with patch("worker.clients.timeseries.AsyncClient", return_value=client):
                db = TimeSeriesDbClient("http://db.test")
                with pytest.raises(httpx.HTTPError):
                    await db.write(bid_factory(id=1))
