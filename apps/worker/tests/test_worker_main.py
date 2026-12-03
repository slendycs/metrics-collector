import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest
from fastapi import FastAPI

from worker.main import _register_loop, app, lifespan


def _http_error() -> httpx.HTTPStatusError:
    return httpx.HTTPStatusError(
        "503 Service Unavailable",
        request=httpx.Request("POST", "http://dispatcher.test/register"),
        response=httpx.Response(503),
    )


def _make_worker(register_side_effect=None) -> MagicMock:
    """Собирает мок воркера с предсказуемым id и async-методами."""
    worker = MagicMock()
    worker.id = 7
    worker.register = AsyncMock(side_effect=register_side_effect)
    worker.shutdown = AsyncMock()
    return worker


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
    @allure.title("lifespan запускает регистрацию и останавливает воркер [UNIT]")
    async def test_lifespan_creates_registration_task_and_shuts_down(self):
        with allure.step("Подготовить мок воркера и приложение"):
            test_app = FastAPI()
            worker = _make_worker()
            created_tasks = []
            real_create_task = asyncio.create_task

            def record_task(coro, **kwargs):
                task = real_create_task(coro, **kwargs)
                created_tasks.append(task)
                return task

        with allure.step("Открыть lifespan и дать задаче регистрации стартовать"):
            with (
                patch("worker.main.create_worker", return_value=worker) as create,
                patch(
                    "worker.main.asyncio.create_task",
                    side_effect=record_task,
                ),
            ):
                async with lifespan(test_app):
                    await asyncio.sleep(0)
                    with allure.step("Проверить создание воркера и state"):
                        create.assert_called_once_with()
                        assert test_app.state.worker is worker
                    with allure.step("Проверить единственный вызов регистрации"):
                        worker.register.assert_awaited_once_with()

        with allure.step("Проверить отмену фоновой задачи после выхода"):
            assert len(created_tasks) == 1
            assert created_tasks[0].done()

        with allure.step("Проверить остановку воркера после выхода"):
            worker.shutdown.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("lifespan не падает при недоступном диспетчере [UNIT]")
    async def test_lifespan_survives_register_error(self):
        with allure.step("Подготовить воркера с ошибкой регистрации"):
            test_app = FastAPI()
            worker = _make_worker(register_side_effect=_http_error())

        with allure.step("Открыть lifespan при недоступном диспетчере"):
            with (
                patch("worker.main.create_worker", return_value=worker),
                patch("worker.main.logger") as logger,
            ):
                async with lifespan(test_app):
                    await asyncio.sleep(0)
                    with allure.step("Проверить, что приложение всё равно стартует"):
                        assert test_app.state.worker is worker
                    with allure.step("Проверить warning о недоступности"):
                        logger.warning.assert_called_once()

        with allure.step("Проверить, что воркер всё равно остановлен"):
            worker.shutdown.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_register_loop пишет info только при первой успешной регистрации [UNIT]")
    async def test_register_loop_logs_info_once(self):
        with allure.step("Подготовить успешного воркера и остановку после двух итераций"):
            worker = _make_worker()
            sleep = AsyncMock(side_effect=[None, asyncio.CancelledError])

        with allure.step("Запустить цикл регистрации до отмены"):
            with (
                patch("worker.main.logger") as logger,
                patch("worker.main.asyncio.sleep", new=sleep),
                pytest.raises(asyncio.CancelledError),
            ):
                await _register_loop(worker, 10.0)

        with allure.step("Проверить два вызова регистрации и один info"):
            assert worker.register.await_count == 2
            logger.info.assert_called_once()

        with allure.step("Проверить паузу между итерациями"):
            assert sleep.await_args_list[0].args == (10.0,)

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_register_loop при HTTPError пишет warning и повторяет через паузу [UNIT]")
    async def test_register_loop_retries_after_http_error(self):
        with allure.step("Подготовить воркера, падающего HTTPError"):
            worker = _make_worker(register_side_effect=_http_error())
            sleep = AsyncMock(side_effect=asyncio.CancelledError)

        with allure.step("Запустить цикл регистрации до отмены"):
            with (
                patch("worker.main.logger") as logger,
                patch("worker.main.asyncio.sleep", new=sleep),
                pytest.raises(asyncio.CancelledError),
            ):
                await _register_loop(worker, 5.0)

        with allure.step("Проверить warning о недоступности"):
            logger.warning.assert_called_once()
            assert "unavailable" in logger.warning.call_args.args[0]

        with allure.step("Проверить повтор через заданный интервал"):
            sleep.assert_awaited_once_with(5.0)

        with allure.step("Проверить отсутствие info без успешной регистрации"):
            logger.info.assert_not_called()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_register_loop восстанавливается после ошибки регистрации [UNIT]")
    async def test_register_loop_recovers_after_error(self):
        with allure.step("Подготовить ошибку на первой попытке и успех на второй"):
            worker = _make_worker(register_side_effect=[_http_error(), None, None])
            sleep = AsyncMock(
                side_effect=[None, None, asyncio.CancelledError]
            )

        with allure.step("Запустить цикл до отмены"):
            with (
                patch("worker.main.logger") as logger,
                patch("worker.main.asyncio.sleep", new=sleep),
                pytest.raises(asyncio.CancelledError),
            ):
                await _register_loop(worker, 2.0)

        with allure.step("Проверить warning об ошибке и info о восстановлении"):
            logger.warning.assert_called_once()
            assert "unavailable" in logger.warning.call_args.args[0]
            logger.info.assert_called_once()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_register_loop пробрасывает CancelledError при отмене регистрации [UNIT]")
    async def test_register_loop_propagates_cancelled_error(self):
        with allure.step("Подготовить воркера, отменяющего регистрацию"):
            worker = _make_worker(register_side_effect=asyncio.CancelledError)
            sleep = AsyncMock()

        with allure.step("Запустить цикл и ожидать CancelledError"):
            with (
                patch("worker.main.logger") as logger,
                patch("worker.main.asyncio.sleep", new=sleep),
                pytest.raises(asyncio.CancelledError),
            ):
                await _register_loop(worker, 1.0)

        with allure.step("Проверить отсутствие логов и паузы после отмены"):
            logger.warning.assert_not_called()
            logger.info.assert_not_called()
            sleep.assert_not_awaited()