import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import allure
import pytest
from fastapi import FastAPI

from buffer import BufferException
from dispatcher.main import _watchdog_loop, app, lifespan


class TestDispatcherMain:
    @pytest.mark.unit
    @allure.title("Приложение регистрирует маршруты регистрации, статуса и health [UNIT]")
    def test_app_registers_routers(self):
        with allure.step("Собрать пути из OpenAPI-схемы приложения"):
            paths = set(app.openapi()["paths"])

        with allure.step("Проверить наличие маршрутов диспетчера и service"):
            assert "/register" in paths
            assert "/update-status" in paths
            assert "/health" in paths

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("lifespan создаёт менеджер и запускает подписку и watchdog [UNIT]")
    async def test_lifespan_starts_background_tasks(self):
        with allure.step("Подготовить мок буфера и менеджера"):
            test_app = FastAPI()
            buffer = MagicMock()
            buffer.ping = AsyncMock()
            buffer.subscribe = AsyncMock()
            buffer.aclose = AsyncMock()
            manager = MagicMock()
            manager.on_buffer_updated = AsyncMock()
            manager.watchdog = AsyncMock()

        with allure.step("Открыть lifespan приложения"):
            with (
                patch("dispatcher.main.create_buffer", return_value=buffer) as create,
                patch("dispatcher.main.WorkerManager", return_value=manager) as manager_cls,
                patch("dispatcher.main.DispatcherStatsClient") as stats_cls,
            ):
                async with lifespan(test_app):
                    await asyncio.sleep(0)
                    with allure.step("Проверить создание буфера и менеджера"):
                        create.assert_called_once_with()
                        manager_cls.assert_called_once()
                        stats_cls.assert_called_once()
                        assert test_app.state.buffer is buffer
                        assert test_app.state.manager is manager
                        buffer.ping.assert_awaited_once_with()

                    with allure.step("Проверить запуск подписки на обновления буфера"):
                        buffer.subscribe.assert_called_once_with(
                            manager.on_buffer_updated
                        )

        with allure.step("Проверить закрытие буфера после остановки"):
            buffer.aclose.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("lifespan пробрасывает ошибку ping и закрывает буфер [UNIT]")
    async def test_lifespan_propagates_ping_error(self):
        with allure.step("Подготовить буфер с ошибкой ping"):
            test_app = FastAPI()
            buffer = MagicMock()
            buffer.ping = AsyncMock(side_effect=BufferException("redis down"))
            buffer.aclose = AsyncMock()

        with allure.step("Открыть lifespan и ожидать ошибку"):
            with (
                patch("dispatcher.main.create_buffer", return_value=buffer),
                patch("dispatcher.main.logger") as logger,
                pytest.raises(BufferException, match="redis down"),
            ):
                async with lifespan(test_app):
                    pass

        with allure.step("Проверить critical-запись в лог"):
            logger.critical.assert_called_once()

        with allure.step("Проверить, что state не установлен и буфер закрыт"):
            assert not hasattr(test_app.state, "buffer")
            buffer.aclose.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("lifespan закрывает буфер при исключении внутри приложения [UNIT]")
    async def test_lifespan_closes_buffer_on_error(self):
        with allure.step("Подготовить приложение и мок буфера"):
            test_app = FastAPI()
            buffer = MagicMock()
            buffer.ping = AsyncMock()
            buffer.subscribe = AsyncMock()
            buffer.aclose = AsyncMock()
            manager = MagicMock()
            manager.on_buffer_updated = AsyncMock()

        with allure.step("Вызвать lifespan с исключением внутри"):
            with (
                patch("dispatcher.main.create_buffer", return_value=buffer),
                patch("dispatcher.main.WorkerManager", return_value=manager),
                patch("dispatcher.main.DispatcherStatsClient"),
            ):
                with pytest.raises(RuntimeError, match="boom"):
                    async with lifespan(test_app):
                        raise RuntimeError("boom")

        with allure.step("Проверить закрытие буфера"):
            buffer.aclose.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_watchdog_loop переживает ошибку и продолжает проверки [UNIT]")
    async def test_watchdog_loop_survives_errors(self):
        with allure.step("Подготовить менеджер, падающий на первом вызове"):
            calls = 0
            reached = asyncio.Event()
            manager = MagicMock()

            async def watchdog() -> None:
                nonlocal calls
                calls += 1
                if calls == 1:
                    raise RuntimeError("boom")
                reached.set()

            manager.watchdog = watchdog

        with allure.step("Запустить цикл watchdog"):
            with patch("dispatcher.main.logger") as logger:
                task = asyncio.create_task(_watchdog_loop(manager, 0))
                try:
                    await asyncio.wait_for(reached.wait(), timeout=1)
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        with allure.step("Проверить повторные вызовы и запись ошибки"):
            assert calls >= 2
            logger.error.assert_called_once()
