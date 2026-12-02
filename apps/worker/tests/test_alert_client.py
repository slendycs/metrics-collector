from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest

from models import WorkerBidDTO
from worker.clients.alerts import AlertClient


def _mock_http_client(response):
    """Собирает мок AsyncClient, поддерживающий async with и post."""
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=response)
    return client


class TestAlertClient:
    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident при пустом pagerduty_url возвращает локальный id [UNIT]")
    async def test_create_incident_local_when_url_empty(self, bid_factory):
        with allure.step("Создать клиент с пустым pagerduty_url"):
            alerts = AlertClient("")

        with allure.step("Создать инцидент без HTTP"):
            with patch("worker.clients.alerts.AsyncClient") as client_cls:
                incident_id = await alerts.create_incident(
                    bid_factory(id=17), "cpu_load"
                )

        with allure.step("Проверить синтетический id и отсутствие HTTP"):
            assert incident_id == "local-incident-17"
            client_cls.assert_not_called()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident отправляет заявку и метрику на /incidents [UNIT]")
    async def test_create_incident_sends_payload(self, bid_factory):
        with allure.step("Подготовить заявку и ответ с id инцидента"):
            bid = bid_factory(id=21)
            response = MagicMock()
            response.json.return_value = {"id": "INC-42"}
            client = _mock_http_client(response)

        with allure.step("Создать инцидент"):
            with patch(
                "worker.clients.alerts.AsyncClient", return_value=client
            ) as client_cls:
                alerts = AlertClient("http://pager.test")
                incident_id = await alerts.create_incident(bid, "ram_load")

        with allure.step("Проверить возвращённый id"):
            assert incident_id == "INC-42"

        with allure.step("Проверить создание клиента с таймаутом 5 секунд"):
            client_cls.assert_called_once_with(timeout=5.0)

        with allure.step("Проверить URL и payload запроса"):
            client.post.assert_awaited_once_with(
                "http://pager.test/incidents",
                json={
                    "bid": WorkerBidDTO.model_validate(bid).model_dump(mode="json"),
                    "metric": "ram_load",
                },
            )

        with allure.step("Проверить наличие id в payload заявки"):
            assert client.post.call_args.kwargs["json"]["bid"]["id"] == 21

        with allure.step("Проверить проверку кода ответа"):
            response.raise_for_status.assert_called_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident берёт incident_id при отсутствии id [UNIT]")
    async def test_create_incident_falls_back_to_incident_id(self, bid_factory):
        with allure.step("Подготовить ответ с incident_id"):
            response = MagicMock()
            response.json.return_value = {"incident_id": 99}
            client = _mock_http_client(response)

        with allure.step("Создать инцидент"):
            with patch("worker.clients.alerts.AsyncClient", return_value=client):
                alerts = AlertClient("http://pager.test")
                incident_id = await alerts.create_incident(
                    bid_factory(id=1), "cpu_load"
                )

        with allure.step("Проверить строковый id из incident_id"):
            assert incident_id == "99"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident убирает завершающий слеш из pagerduty_url [UNIT]")
    async def test_create_incident_strips_trailing_slash(self, bid_factory):
        with allure.step("Подготовить клиент с завершающим слешем"):
            response = MagicMock()
            response.json.return_value = {"id": "INC-1"}
            client = _mock_http_client(response)

        with allure.step("Создать инцидент"):
            with patch("worker.clients.alerts.AsyncClient", return_value=client):
                alerts = AlertClient("http://pager.test/")
                await alerts.create_incident(bid_factory(id=2), "cpu_load")

        with allure.step("Проверить URL без двойного слеша"):
            assert client.post.call_args.args[0] == "http://pager.test/incidents"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident пробрасывает HTTPError от PagerDuty [UNIT]")
    async def test_create_incident_propagates_http_error(self, bid_factory):
        with allure.step("Подготовить ответ, падающий raise_for_status"):
            response = MagicMock()
            response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "500 Server Error",
                request=httpx.Request("POST", "http://pager.test/incidents"),
                response=httpx.Response(500),
            )
            client = _mock_http_client(response)

        with allure.step("Создать инцидент и ожидать HTTPError"):
            with patch("worker.clients.alerts.AsyncClient", return_value=client):
                alerts = AlertClient("http://pager.test")
                with pytest.raises(httpx.HTTPError):
                    await alerts.create_incident(bid_factory(id=1), "cpu_load")
