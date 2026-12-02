from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest

from worker.clients.alerts import AlertClient


def _mock_http_client(response):
    """Собирает мок AsyncClient, поддерживающий async with и post."""
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=response)
    return client


def _expected_payload(bid, metric, *, routing_key="", source="metrics-collector"):
    """Ожидаемый payload PagerDuty Events API v2."""
    return {
        "routing_key": routing_key,
        "event_action": "trigger",
        "dedup_key": f"metrics-{bid.id}",
        "payload": {
            "summary": f"Anomaly on {bid.source_name}: {metric}",
            "source": source,
            "severity": "warning",
            "custom_details": {
                "bid_id": bid.id,
                "source_name": bid.source_name,
                "source_type": bid.source_type.value,
                "metric": metric,
                "cpu_load": bid.stats.cpu_load,
                "ram_load": bid.stats.ram_load,
                "disk_read": bid.stats.disk_read,
                "disk_write": bid.stats.disk_write,
                "load_average": bid.stats.load_average,
                "timestamp": bid.stats.timestamp.isoformat(),
            },
        },
    }


class TestAlertClient:
    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident при пустом pagerduty_url возвращает metrics-id [UNIT]")
    async def test_create_incident_local_when_url_empty(self, bid_factory):
        with allure.step("Создать клиент с пустым pagerduty_url"):
            alerts = AlertClient("")

        with allure.step("Создать инцидент без HTTP"):
            with patch("worker.clients.alerts.AsyncClient") as client_cls:
                incident_id = await alerts.create_incident(
                    bid_factory(id=17), "cpu_load"
                )

        with allure.step("Проверить синтетический id и отсутствие HTTP"):
            assert incident_id == "metrics-17"
            client_cls.assert_not_called()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident отправляет Events API v2 payload [UNIT]")
    async def test_create_incident_sends_events_payload(self, bid_factory):
        with allure.step("Подготовить заявку и ответ с dedup_key"):
            bid = bid_factory(id=21)
            response = MagicMock()
            response.json.return_value = {"dedup_key": "returned-key"}
            client = _mock_http_client(response)

        with allure.step("Создать инцидент"):
            with patch(
                "worker.clients.alerts.AsyncClient", return_value=client
            ) as client_cls:
                alerts = AlertClient(
                    "http://pager.test/v2/enqueue", routing_key="rk-1"
                )
                incident_id = await alerts.create_incident(bid, "ram_load")

        with allure.step("Проверить создание клиента с таймаутом 5 секунд"):
            client_cls.assert_called_once_with(timeout=5.0)

        with allure.step("Проверить URL endpoint и payload Events API v2"):
            client.post.assert_awaited_once_with(
                "http://pager.test/v2/enqueue",
                json=_expected_payload(bid, "ram_load", routing_key="rk-1"),
            )

        with allure.step("Проверить проверку кода ответа"):
            response.raise_for_status.assert_called_once_with()

        with allure.step("Проверить dedup_key из ответа"):
            assert incident_id == "returned-key"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident передаёт severity=warning и source [UNIT]")
    async def test_create_incident_payload_defaults(self, bid_factory):
        with allure.step("Подготовить клиент с путём в endpoint"):
            response = MagicMock()
            response.json.return_value = {}
            client = _mock_http_client(response)

        with allure.step("Создать инцидент"):
            with patch("worker.clients.alerts.AsyncClient", return_value=client):
                alerts = AlertClient("http://pager.test/v2/enqueue")
                await alerts.create_incident(bid_factory(id=5), "cpu_load")

        with allure.step("Проверить поля payload"):
            payload = client.post.call_args.kwargs["json"]
            assert payload["event_action"] == "trigger"
            assert payload["payload"]["severity"] == "warning"
            assert payload["payload"]["source"] == "metrics-collector"
            assert payload["dedup_key"] == "metrics-5"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident возвращает синтетический dedup_key при пустом ответе [UNIT]")
    async def test_create_incident_falls_back_to_local_dedup_key(self, bid_factory):
        with allure.step("Подготовить ответ без dedup_key"):
            response = MagicMock()
            response.json.return_value = {}
            client = _mock_http_client(response)

        with allure.step("Создать инцидент"):
            with patch("worker.clients.alerts.AsyncClient", return_value=client):
                alerts = AlertClient("http://pager.test/v2/enqueue")
                incident_id = await alerts.create_incident(
                    bid_factory(id=33), "cpu_load"
                )

        with allure.step("Проверить синтетический dedup_key"):
            assert incident_id == "metrics-33"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident убирает пробелы вокруг pagerduty_url [UNIT]")
    async def test_create_incident_strips_whitespace(self, bid_factory):
        with allure.step("Подготовить клиент с пробелами вокруг URL"):
            response = MagicMock()
            response.json.return_value = {}
            client = _mock_http_client(response)

        with allure.step("Создать инцидент"):
            with patch("worker.clients.alerts.AsyncClient", return_value=client):
                alerts = AlertClient("  http://pager.test/v2/enqueue  ")
                await alerts.create_incident(bid_factory(id=2), "cpu_load")

        with allure.step("Проверить URL без пробелов"):
            assert client.post.call_args.args[0] == "http://pager.test/v2/enqueue"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("create_incident пробрасывает HTTPError от PagerDuty [UNIT]")
    async def test_create_incident_propagates_http_error(self, bid_factory):
        with allure.step("Подготовить ответ, падающий raise_for_status"):
            response = MagicMock()
            response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "500 Server Error",
                request=httpx.Request("POST", "http://pager.test/v2/enqueue"),
                response=httpx.Response(500),
            )
            client = _mock_http_client(response)

        with allure.step("Создать инцидент и ожидать HTTPError"):
            with patch("worker.clients.alerts.AsyncClient", return_value=client):
                alerts = AlertClient("http://pager.test/v2/enqueue")
                with pytest.raises(httpx.HTTPError):
                    await alerts.create_incident(bid_factory(id=1), "cpu_load")
