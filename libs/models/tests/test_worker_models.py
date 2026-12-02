import allure
import pytest
from pydantic import ValidationError

from models import (
    Bid,
    WorkerBidDTO,
    WorkerRegistration,
    WorkerStatus,
    WorkerStatusUpdate,
)


class TestWorkerModels:
    @pytest.mark.unit
    @allure.title("WorkerStatus содержит IDLE, BUSY и UNAVAILABLE [UNIT]")
    def test_worker_status_values(self):
        with allure.step("Перечислить значения WorkerStatus"):
            values = [item.value for item in WorkerStatus]

        with allure.step("Проверить порядок и строковое сравнение"):
            assert values == ["IDLE", "BUSY", "UNAVAILABLE"]
            assert WorkerStatus.IDLE == "IDLE"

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
    @allure.title("WorkerRegistration принимает граничные worker_id и priority [UNIT]")
    def test_registration_accepts_boundary_values(self):
        with allure.step("Создать регистрацию с worker_id=1 и priority=1"):
            registration = WorkerRegistration(
                worker_id=1,
                url="http://worker.test",
                priority=1,
            )

        with allure.step("Проверить граничные значения"):
            assert registration.worker_id == 1
            assert registration.priority == 1

    @pytest.mark.unit
    @allure.title("WorkerRegistration отклоняет неверный {field}={value} [UNIT]")
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            pytest.param("worker_id", 0, id="worker-id-zero"),
            pytest.param("worker_id", -1, id="worker-id-negative"),
            pytest.param("priority", 0, id="priority-zero"),
            pytest.param("priority", -2, id="priority-negative"),
        ],
    )
    def test_registration_rejects_invalid_values(self, field, value):
        with allure.step(f"Подготовить поля регистрации с {field}={value}"):
            values = {"worker_id": 1, "url": "http://worker.test", "priority": 1}
            values[field] = value

        with allure.step("Ожидать ошибку валидации"):
            with pytest.raises(ValidationError):
                WorkerRegistration(**values)

    @pytest.mark.unit
    @allure.title("WorkerRegistration требует url [UNIT]")
    def test_registration_requires_url(self):
        with allure.step("Попытаться создать регистрацию без url"):
            with pytest.raises(ValidationError):
                WorkerRegistration(worker_id=1, priority=1)

    @pytest.mark.unit
    @allure.title("WorkerStatusUpdate по умолчанию IDLE и t_service=0 [UNIT]")
    def test_status_update_defaults(self):
        with allure.step("Создать обновление статуса только с id и task_id"):
            update = WorkerStatusUpdate(worker_id=1, task_id=7)

        with allure.step("Проверить значения по умолчанию"):
            assert update.status is WorkerStatus.IDLE
            assert update.t_service == 0.0

    @pytest.mark.unit
    @allure.title("WorkerStatusUpdate принимает явный статус и t_service=0 [UNIT]")
    def test_status_update_accepts_explicit_values(self):
        with allure.step("Создать обновление с явным статусом и нулевым временем"):
            update = WorkerStatusUpdate(
                worker_id=2,
                task_id=9,
                status=WorkerStatus.BUSY,
                t_service=0.0,
            )

        with allure.step("Проверить сохранённые значения"):
            assert update.status is WorkerStatus.BUSY
            assert update.t_service == 0.0

    @pytest.mark.unit
    @allure.title("WorkerStatusUpdate отклоняет некорректные поля [UNIT]")
    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"worker_id": 0}, id="worker-id-zero"),
            pytest.param({"t_service": -0.1}, id="negative-service-time"),
            pytest.param({"status": "unknown"}, id="unknown-status"),
        ],
    )
    def test_status_update_rejects_invalid_fields(self, overrides):
        with allure.step("Подготовить значения с некорректным полем"):
            values = {"worker_id": 1, "task_id": 7}
            values.update(overrides)

        with allure.step("Ожидать ошибку валидации"):
            with pytest.raises(ValidationError):
                WorkerStatusUpdate(**values)

    @pytest.mark.unit
    @allure.title("WorkerBidDTO собирается из Bid с id [UNIT]")
    def test_worker_bid_dto_is_built_from_bid_with_id(self, bid_factory):
        with allure.step("Создать Bid с id=12 и преобразовать в WorkerBidDTO"):
            bid = bid_factory(id=12)
            dto = WorkerBidDTO.model_validate(bid)

        with allure.step("Проверить поля DTO и глобальный id"):
            assert isinstance(dto, WorkerBidDTO)
            assert dto.id == 12
            assert dto.source_name == bid.source_name
            assert dto.source_type is bid.source_type
            assert dto.stats.cpu_load == bid.stats.cpu_load

    @pytest.mark.unit
    @allure.title("WorkerBidDTO отклоняет Bid без id [UNIT]")
    def test_worker_bid_dto_rejects_bid_without_id(self, bid_factory):
        with allure.step("Создать Bid с id=None"):
            bid = bid_factory(id=None)

        with allure.step("Ожидать ошибку валидации"):
            with pytest.raises(ValidationError):
                WorkerBidDTO.model_validate(bid)

    @pytest.mark.unit
    @allure.title("WorkerBidDTO принимает payload с id [UNIT]")
    def test_worker_bid_dto_accepts_payload(self, bid_factory):
        with allure.step("Собрать JSON-payload из WorkerBidDTO"):
            payload = WorkerBidDTO.model_validate(bid_factory(id=5)).model_dump(
                mode="json"
            )

        with allure.step("Провалидировать payload обратно"):
            dto = WorkerBidDTO.model_validate(payload)

        with allure.step("Проверить id"):
            assert dto.id == 5

    @pytest.mark.unit
    @allure.title("WorkerBidDTO сериализуется с полем id [UNIT]")
    def test_worker_bid_dto_serializes_with_id(self, bid_factory):
        with allure.step("Сериализовать WorkerBidDTO в JSON"):
            payload = WorkerBidDTO.model_validate(bid_factory(id=21)).model_dump_json()

        with allure.step("Проверить наличие id и ключевых полей"):
            assert '"id":21' in payload
            assert '"source_name":"agent-1"' in payload

    @pytest.mark.unit
    @allure.title("WorkerBidDTO.to_obj использует id из DTO [UNIT]")
    def test_worker_bid_dto_to_obj_uses_own_id(self, bid_factory):
        with allure.step("Преобразовать Bid в WorkerBidDTO и обратно без аргумента"):
            restored = WorkerBidDTO.model_validate(bid_factory(id=33)).to_obj()

        with allure.step("Проверить восстановленный Bid и его id"):
            assert isinstance(restored, Bid)
            assert restored.id == 33
            assert restored.source_name == "agent-1"

    @pytest.mark.unit
    @allure.title("WorkerBidDTO.to_obj переопределяет id явным аргументом [UNIT]")
    def test_worker_bid_dto_to_obj_overrides_id(self, bid_factory):
        with allure.step("Преобразовать Bid в WorkerBidDTO и обратно с bid_id=99"):
            restored = WorkerBidDTO.model_validate(bid_factory(id=33)).to_obj(99)

        with allure.step("Проверить, что id взят из аргумента"):
            assert restored.id == 99
