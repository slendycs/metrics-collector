from unittest.mock import MagicMock

import allure
import httpx
import pytest

from models import Bid, WorkerBidDTO
from worker.config import get_worker
from worker.main import app


async def _post(path: str, payload: dict, worker) -> httpx.Response:
    """Шлёт POST в ASGI-приложение с подменённым воркером."""
    app.dependency_overrides[get_worker] = lambda: worker
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://worker.test"
        ) as client:
            return await client.post(path, json=payload)
    finally:
        app.dependency_overrides.pop(get_worker, None)


def _free_worker() -> MagicMock:
    worker = MagicMock()
    worker.busy = False
    worker.run = MagicMock()
    return worker


class TestProcessRoute:
    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("POST /process принимает заявку с 202 и запускает обработку [UNIT]")
    async def test_process_accepts_bid(self, bid_factory):
        with allure.step("Подготовить свободного воркера и заявку с id"):
            worker = _free_worker()
            bid = bid_factory(id=7)
            payload = WorkerBidDTO.model_validate(bid).model_dump(mode="json")

        with allure.step("Отправить заявку на /process"):
            response = await _post("/process", payload, worker)

        with allure.step("Проверить код ответа"):
            assert response.status_code == 202

        with allure.step("Проверить вызов run с восстановленным Bid"):
            worker.run.assert_called_once()
            restored = worker.run.call_args.args[0]
            assert isinstance(restored, Bid)
            assert restored.id == 7
            assert restored.source_name == bid.source_name

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("POST /process возвращает 409, если воркер занят [UNIT]")
    async def test_process_rejects_busy_worker(self, bid_factory):
        with allure.step("Подготовить занятого воркера"):
            worker = _free_worker()
            worker.busy = True
            payload = WorkerBidDTO.model_validate(
                bid_factory(id=8)
            ).model_dump(mode="json")

        with allure.step("Отправить заявку на /process"):
            response = await _post("/process", payload, worker)

        with allure.step("Проверить код 409 и отсутствие запуска обработки"):
            assert response.status_code == 409
            worker.run.assert_not_called()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("POST /process отклоняет заявку без id [UNIT]")
    async def test_process_rejects_bid_without_id(self, bid_factory):
        with allure.step("Подготовить payload без поля id"):
            worker = _free_worker()
            payload = WorkerBidDTO.model_validate(
                bid_factory(id=9)
            ).model_dump(mode="json")
            payload.pop("id")

        with allure.step("Отправить заявку на /process"):
            response = await _post("/process", payload, worker)

        with allure.step("Проверить код 422 и отсутствие запуска обработки"):
            assert response.status_code == 422
            worker.run.assert_not_called()
