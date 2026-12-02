from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest
from fastapi import FastAPI

from worker.main import app, lifespan


def _http_error() -> httpx.HTTPStatusError:
    return httpx.HTTPStatusError(
        "503 Service Unavailable",
        request=httpx.Request("POST", "http://dispatcher.test/register"),
        response=httpx.Response(503),
    )


class TestWorkerMain:
    @pytest.mark.unit
    @allure.title("Приложение регистрирует маршруты process и health [UNIT]")
    def test_app_registers_routers(self):
        with allure.step("Собрать пути из OpenAPI-схемы приложения"):
            paths = set(app.openapi()["paths"])

        with allure.step("Проверить наличие маршрутов воркера и service"):
            assert "/process" in paths
            assert "/health" in paths

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("lifespan регистрирует воркер и останавливает его при выходе [UNIT]")
    async def test_lifespan_registers_and_shuts_down(self):
        with allure.step("Подготовить мок воркера"):
            test_app = FastAPI()
            worker = MagicMock()
            worker.register = AsyncMock()
            worker.shutdown = AsyncMock()

        with allure.step("Открыть lifespan приложения"):
            with patch(
                "worker.main.create_worker", return_value=worker
            ) as create:
                async with lifespan(test_app):
                    with allure.step("Проверить регистрацию и состояние приложения"):
                        create.assert_called_once_with()
                        worker.register.assert_awaited_once_with()
                        assert test_app.state.worker is worker

        with allure.step("Проверить остановку воркера после выхода"):
            worker.shutdown.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("lifespan пишет critical и пробрасывает ошибку регистрации [UNIT]")
    async def test_lifespan_propagates_register_error(self):
        with allure.step("Подготовить воркера с ошибкой регистрации"):
            test_app = FastAPI()
            worker = MagicMock()
            worker.register = AsyncMock(side_effect=_http_error())
            worker.shutdown = AsyncMock()

        with allure.step("Открыть lifespan и ожидать ошибку"):
            with (
                patch("worker.main.create_worker", return_value=worker),
                patch("worker.main.logger") as logger,
                pytest.raises(httpx.HTTPError),
            ):
                async with lifespan(test_app):
                    pass

        with allure.step("Проверить critical-запись в лог"):
            logger.critical.assert_called_once()

        with allure.step("Проверить, что state не установлен и shutdown не вызван"):
            assert not hasattr(test_app.state, "worker")
            worker.shutdown.assert_not_awaited()
