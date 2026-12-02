from unittest.mock import AsyncMock, MagicMock

import allure
import httpx
import pytest

from dispatcher.config import get_manager
from dispatcher.main import app
from dispatcher.worker import WorkerClient


async def _post(path: str, payload: dict, manager) -> httpx.Response:
    """Шлёт POST в ASGI-приложение с подменённым менеджером воркеров."""
    app.dependency_overrides[get_manager] = lambda: manager
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://dispatcher.test"
        ) as client:
            return await client.post(path, json=payload)
    finally:
        app.dependency_overrides.pop(get_manager, None)


class TestWorkersRoutes:
    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("POST /register создаёт WorkerClient и регистрирует его [UNIT]")
    async def test_register_worker(self):
        with allure.step("Подготовить менеджер с мок-регистрацией"):
            manager = MagicMock()
            manager.add_worker = AsyncMock()

        with allure.step("Отправить регистрацию воркера"):
            response = await _post(
                "/register",
                {"worker_id": 3, "url": "http://worker.test", "priority": 2},
                manager,
            )

        with allure.step("Проверить код ответа"):
            assert response.status_code == 200

        with allure.step("Проверить переданного воркера"):
            manager.add_worker.assert_awaited_once()
            worker = manager.add_worker.call_args.args[0]
            assert isinstance(worker, WorkerClient)
            assert worker.id == 3
            assert worker.priority == 2
            assert worker._url == "http://worker.test"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("POST /register отклоняет некорректную регистрацию [UNIT]")
    @pytest.mark.parametrize(
        "payload",
        [
            pytest.param(
                {"worker_id": 0, "url": "http://worker.test", "priority": 1},
                id="worker-id",
            ),
            pytest.param(
                {"worker_id": 1, "url": "http://worker.test", "priority": 0},
                id="priority",
            ),
            pytest.param(
                {"worker_id": 1, "priority": 1},
                id="missing-url",
            ),
        ],
    )
    async def test_register_rejects_invalid_payload(self, payload):
        with allure.step("Подготовить менеджер с мок-регистрацией"):
            manager = MagicMock()
            manager.add_worker = AsyncMock()

        with allure.step("Отправить некорректную регистрацию"):
            response = await _post("/register", payload, manager)

        with allure.step("Проверить код 422 и отсутствие вызова менеджера"):
            assert response.status_code == 422
            manager.add_worker.assert_not_awaited()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("POST /update-status передаёт освобождение воркера менеджеру [UNIT]")
    async def test_update_status(self):
        with allure.step("Подготовить менеджер с мок-обработкой освобождения"):
            manager = MagicMock()
            manager.on_worker_free = AsyncMock(return_value=True)

        with allure.step("Отправить освобождение воркера"):
            response = await _post(
                "/update-status",
                {"worker_id": 5, "task_id": 17, "t_service": 1.5},
                manager,
            )

        with allure.step("Проверить код ответа"):
            assert response.status_code == 200

        with allure.step("Проверить аргументы менеджера"):
            manager.on_worker_free.assert_awaited_once_with(
                worker_id=5,
                task_id=17,
                t_service=1.5,
            )

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("POST /update-status подставляет статус IDLE и t_service=0 [UNIT]")
    async def test_update_status_defaults(self):
        with allure.step("Подготовить менеджер с мок-обработкой освобождения"):
            manager = MagicMock()
            manager.on_worker_free = AsyncMock(return_value=True)

        with allure.step("Отправить минимальное сообщение воркера"):
            response = await _post(
                "/update-status",
                {"worker_id": 5, "task_id": 17},
                manager,
            )

        with allure.step("Проверить код ответа и значения по умолчанию"):
            assert response.status_code == 200
            manager.on_worker_free.assert_awaited_once_with(
                worker_id=5,
                task_id=17,
                t_service=0.0,
            )

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("POST /update-status отклоняет отрицательный t_service [UNIT]")
    async def test_update_status_rejects_negative_duration(self):
        with allure.step("Подготовить менеджер"):
            manager = MagicMock()
            manager.on_worker_free = AsyncMock(return_value=True)

        with allure.step("Отправить отрицательный t_service"):
            response = await _post(
                "/update-status",
                {"worker_id": 5, "task_id": 17, "t_service": -1},
                manager,
            )

        with allure.step("Проверить код 422 и отсутствие вызова менеджера"):
            assert response.status_code == 422
            manager.on_worker_free.assert_not_awaited()
