from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest

from dispatcher.models import WorkerStatus
from dispatcher.worker import WorkerClient
from models import WorkerBidDTO


def _mock_http_client(response):
    """Собирает мок AsyncClient, поддерживающий async with и post."""
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=response)
    return client


class TestWorkerClient:
    @pytest.mark.unit
    @allure.title("Конструктор воркера сохраняет состояние и убирает слеш из url [UNIT]")
    def test_initial_state(self):
        with allure.step("Создать воркера с завершающим слешем в URL"):
            worker = WorkerClient(
                worker_id=4,
                url="http://worker.test/",
                priority=2,
            )

        with allure.step("Проверить поля и начальное состояние"):
            assert worker.id == 4
            assert worker.priority == 2
            assert worker.status is WorkerStatus.IDLE
            assert worker.current_bid is None
            assert worker.current_slot is None
            assert worker.started_at is None
            assert worker._url == "http://worker.test"

    @pytest.mark.unit
    @allure.title("Свойство url возвращает адрес без завершающего слеша [UNIT]")
    def test_url_property_strips_trailing_slash(self):
        with allure.step("Создать воркера с завершающим слешем в URL"):
            worker = WorkerClient(
                worker_id=1,
                url="http://worker.test/",
                priority=1,
            )

        with allure.step("Проверить адрес воркера"):
            assert worker.url == "http://worker.test"

    @pytest.mark.unit
    @allure.title("update_contact обновляет url и приоритет [UNIT]")
    def test_update_contact_updates_url_and_priority(self):
        with allure.step("Создать воркера с исходным контактом"):
            worker = WorkerClient(
                worker_id=1,
                url="http://old.test",
                priority=3,
            )

        with allure.step("Обновить контакт воркера"):
            worker.update_contact("http://new.test/", priority=1)

        with allure.step("Проверить обновлённые url и приоритет"):
            assert worker.url == "http://new.test"
            assert worker.priority == 1

        with allure.step("Проверить, что состояние обработки не изменилось"):
            assert worker.status is WorkerStatus.IDLE
            assert worker.current_bid is None

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("push отправляет BidDTO на /process и возвращает True при 202 [UNIT]")
    async def test_push_sends_bid_and_returns_true(self, bid_factory):
        with allure.step("Подготовить заявку и ответ 202"):
            bid = bid_factory(id=11)
            response = MagicMock(status_code=202)
            client = _mock_http_client(response)

        with allure.step("Отправить заявку воркеру"):
            with patch(
                "dispatcher.worker.AsyncClient", return_value=client
            ) as client_cls:
                worker = WorkerClient(1, "http://worker.test", priority=1)
                accepted = await worker.push(bid)

        with allure.step("Проверить результат"):
            assert accepted is True

        with allure.step("Проверить создание клиента с таймаутом 5 секунд"):
            client_cls.assert_called_once_with(timeout=5.0)

        with allure.step("Проверить URL и payload запроса"):
            client.post.assert_awaited_once_with(
                "http://worker.test/process",
                json=WorkerBidDTO.model_validate(bid).model_dump(mode="json"),
            )

        with allure.step("Проверить наличие глобального id в payload"):
            payload = client.post.call_args.kwargs["json"]
            assert payload["id"] == 11

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("push возвращает False при ответе HTTP {status_code} [UNIT]")
    @pytest.mark.parametrize(
        "status_code",
        [
            pytest.param(409, id="conflict"),
            pytest.param(500, id="server-error"),
            pytest.param(503, id="unavailable"),
        ],
    )
    async def test_push_returns_false_on_non_202(self, bid_factory, status_code):
        with allure.step("Подготовить заявку и ответ с ошибкой"):
            response = MagicMock(status_code=status_code)
            client = _mock_http_client(response)

        with allure.step("Отправить заявку воркеру"):
            with patch("dispatcher.worker.AsyncClient", return_value=client):
                worker = WorkerClient(1, "http://worker.test", priority=1)
                accepted = await worker.push(bid_factory(id=11))

        with allure.step("Проверить отказ"):
            assert accepted is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("push возвращает False при сетевой ошибке [UNIT]")
    async def test_push_returns_false_on_http_error(self, bid_factory):
        with allure.step("Подготовить клиент, падающий ConnectError"):
            client = _mock_http_client(MagicMock())
            client.post = AsyncMock(side_effect=httpx.ConnectError("worker is down"))

        with allure.step("Отправить заявку воркеру"):
            with patch("dispatcher.worker.AsyncClient", return_value=client):
                worker = WorkerClient(1, "http://worker.test", priority=1)
                accepted = await worker.push(bid_factory(id=11))

        with allure.step("Проверить отказ"):
            assert accepted is False
