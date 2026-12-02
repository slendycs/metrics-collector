import allure
import pytest
from pydantic import ValidationError

from dispatcher.models import (
    WorkerRegistration,
    WorkerStatus,
    WorkerStatusUpdate,
)


class TestDispatcherModels:
    @pytest.mark.unit
    @allure.title("WorkerRegistration сохраняет id, url и приоритет [UNIT]")
    def test_registration_keeps_fields(self):
        with allure.step("Создать регистрацию воркера"):
            registration = WorkerRegistration(
                worker_id=3,
                url="http://worker.test",
                priority=2,
            )

        with allure.step("Проверить поля регистрации"):
            assert registration.worker_id == 3
            assert registration.url == "http://worker.test"
            assert registration.priority == 2

    @pytest.mark.unit
    @allure.title("WorkerRegistration отклоняет worker_id={worker_id} [UNIT]")
    @pytest.mark.parametrize(
        "worker_id",
        [
            pytest.param(0, id="zero"),
            pytest.param(-1, id="negative"),
        ],
    )
    def test_registration_rejects_invalid_worker_id(self, worker_id):
        with allure.step(f"Попытаться создать регистрацию с worker_id={worker_id}"):
            with pytest.raises(ValidationError):
                WorkerRegistration(
                    worker_id=worker_id,
                    url="http://worker.test",
                    priority=1,
                )

    @pytest.mark.unit
    @allure.title("WorkerRegistration отклоняет приоритет меньше 1 [UNIT]")
    def test_registration_rejects_invalid_priority(self):
        with allure.step("Попытаться создать регистрацию с priority=0"):
            with pytest.raises(ValidationError):
                WorkerRegistration(
                    worker_id=1,
                    url="http://worker.test",
                    priority=0,
                )

    @pytest.mark.unit
    @allure.title("WorkerStatusUpdate по умолчанию IDLE и t_service=0 [UNIT]")
    def test_status_update_defaults(self):
        with allure.step("Создать обновление статуса только с id и task_id"):
            update = WorkerStatusUpdate(worker_id=1, task_id=7)

        with allure.step("Проверить значения по умолчанию"):
            assert update.status is WorkerStatus.IDLE
            assert update.t_service == 0.0

    @pytest.mark.unit
    @allure.title("WorkerStatusUpdate отклоняет отрицательный t_service [UNIT]")
    def test_status_update_rejects_negative_service_time(self):
        with allure.step("Попытаться создать обновление с t_service=-1"):
            with pytest.raises(ValidationError):
                WorkerStatusUpdate(worker_id=1, task_id=7, t_service=-1)

    @pytest.mark.unit
    @allure.title("WorkerStatus содержит IDLE, BUSY и UNAVAILABLE [UNIT]")
    def test_worker_status_values(self):
        with allure.step("Проверить значения WorkerStatus"):
            assert [item.value for item in WorkerStatus] == [
                "IDLE",
                "BUSY",
                "UNAVAILABLE",
            ]
