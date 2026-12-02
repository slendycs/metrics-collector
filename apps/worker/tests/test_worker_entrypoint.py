from types import SimpleNamespace
from unittest.mock import patch

import allure
import pytest

from worker.__main__ import main
from worker.config.config import settings
from worker.config.logger import logging_config


class TestWorkerEntrypoint:
    @pytest.mark.unit
    @allure.title("main запускает uvicorn с настройками воркера [UNIT]")
    def test_runs_uvicorn_with_settings(self):
        with allure.step("Подменить uvicorn.run и вызвать main"):
            with patch("worker.__main__.uvicorn.run") as run:
                main()

        with allure.step("Проверить аргументы запуска uvicorn"):
            run.assert_called_once_with(
                "worker.main:app",
                host=settings.uvicorn_host,
                port=settings.uvicorn_port,
                log_level=settings.log_level,
                log_config=logging_config,
            )

    @pytest.mark.unit
    @allure.title("main передаёт в uvicorn подменённые хост, порт и уровень [UNIT]")
    def test_passes_custom_settings_to_uvicorn(self):
        with allure.step("Подготовить подменённые настройки uvicorn"):
            fake_settings = SimpleNamespace(
                uvicorn_host="127.0.0.9",
                uvicorn_port=9124,
                log_level="DEBUG",
            )

        with allure.step("Вызвать main с подменёнными настройками"):
            with (
                patch("worker.__main__.settings", fake_settings),
                patch("worker.__main__.uvicorn.run") as run,
            ):
                main()

        with allure.step("Проверить аргументы вызова uvicorn.run"):
            run.assert_called_once_with(
                "worker.main:app",
                host="127.0.0.9",
                port=9124,
                log_level="DEBUG",
                log_config=logging_config,
            )
