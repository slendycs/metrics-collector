import allure
import pytest
from fastapi import HTTPException

from models import ServerTypes
from stats.collector import StatsCollector
from stats.config import get_collector
from stats.models import EventKind, TaskStatusPayload
from stats.routes.ingest import task_status


class TestIngestRoutes:
    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /intake/take записывает принятую заявку [INTEGRATION]")
    async def test_intake_take_records_accepted(
        self, app, client, collector: StatsCollector, intake_payload
    ):
        with allure.step("Подменить сборщик статистики"):
            app.dependency_overrides[get_collector] = lambda: collector

        with allure.step("Отправить POST /intake/take через ASGI"):
            response = await client.post("/intake/take", json=intake_payload)

        with allure.step("Проверить код ответа и записанное событие"):
            assert response.status_code == 200
            assert collector.generated == 1
            assert collector.rejected == 0
            event = collector.timeline()[0]
            assert event.kind is EventKind.STORED
            assert event.bid_id == 42
            assert event.seq == 7
            assert event.slot == 0

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /intake/take фиксирует отказ буфера [INTEGRATION]")
    async def test_intake_take_records_rejection(
        self, app, client, collector: StatsCollector, intake_payload
    ):
        with allure.step("Подменить сборщик и подготовить отказанную заявку"):
            app.dependency_overrides[get_collector] = lambda: collector
            payload = {**intake_payload, "accepted": False, "slot": None}

        with allure.step("Отправить POST /intake/take через ASGI"):
            response = await client.post("/intake/take", json=payload)

        with allure.step("Проверить rejected и событие BUFFER_REJECT"):
            assert response.status_code == 200
            assert collector.generated == 1
            assert collector.rejected == 1
            assert collector.timeline()[0].kind is EventKind.BUFFER_REJECT

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /webhooks/reject фиксирует техническую потерю [INTEGRATION]")
    async def test_reject_webhook_records_tech_reject(
        self, app, client, collector: StatsCollector, worker_bid_payload
    ):
        with allure.step("Подменить сборщик и подготовить заявку"):
            app.dependency_overrides[get_collector] = lambda: collector

        with allure.step("Отправить POST /webhooks/reject через ASGI"):
            response = await client.post(
                "/webhooks/reject", json={"bid": worker_bid_payload}
            )

        with allure.step("Проверить generated=0, rejected=1 и событие"):
            assert response.status_code == 200
            assert collector.generated == 0
            assert collector.rejected == 1
            event = collector.timeline()[0]
            assert event.kind is EventKind.TECH_REJECT
            assert event.bid_id == 42

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /task-status со status=taken пишет время ожидания [INTEGRATION]")
    async def test_task_status_taken(
        self, app, client, collector: StatsCollector, task_status_payload_factory
    ):
        with allure.step("Подменить сборщик и подготовить событие постановки"):
            app.dependency_overrides[get_collector] = lambda: collector
            payload = task_status_payload_factory(status="taken", duration=2.5)

        with allure.step("Отправить POST /task-status через ASGI"):
            response = await client.post("/task-status", json=payload)

        with allure.step("Проверить T_ож и событие TAKEN"):
            assert response.status_code == 200
            source = collector.summary().sources[0]
            assert source.t_wait == pytest.approx(2.5)
            event = collector.timeline()[0]
            assert event.kind is EventKind.TAKEN
            assert event.value == pytest.approx(2.5)

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /task-status со status=done пишет время обслуживания [INTEGRATION]")
    async def test_task_status_done(
        self, app, client, collector: StatsCollector, task_status_payload_factory
    ):
        with allure.step("Подменить сборщик и подготовить событие завершения"):
            app.dependency_overrides[get_collector] = lambda: collector
            payload = task_status_payload_factory(status="done", duration=3.5)

        with allure.step("Отправить POST /task-status через ASGI"):
            response = await client.post("/task-status", json=payload)

        with allure.step("Проверить T_обсл, served и событие DONE"):
            assert response.status_code == 200
            summary = collector.summary()
            assert summary.sources[0].t_service == pytest.approx(3.5)
            assert summary.sources[0].served == 1
            assert collector.timeline()[0].kind is EventKind.DONE

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /task-status с неизвестным статусом отдаёт 422 [INTEGRATION]")
    async def test_task_status_unknown_returns_422(
        self, app, client, collector: StatsCollector, task_status_payload_factory
    ):
        with allure.step("Подменить сборщик и подготовить неизвестный статус"):
            app.dependency_overrides[get_collector] = lambda: collector
            payload = task_status_payload_factory(status="flying")

        with allure.step("Отправить POST /task-status через ASGI"):
            response = await client.post("/task-status", json=payload)

        with allure.step("Проверить код 422 и сообщение об ошибке"):
            assert response.status_code == 422
            assert "Unknown status" in response.json()["detail"]

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /timeline отдаёт календарь событий [INTEGRATION]")
    async def test_timeline_endpoint(
        self, app, client, collector: StatsCollector, intake_payload
    ):
        with allure.step("Подменить сборщик и записать событие"):
            app.dependency_overrides[get_collector] = lambda: collector
            collector.record_intake(
                42, 7, "agent-1", ServerTypes.TEST, True, 0, at=0.0
            )

        with allure.step("Запросить GET /timeline через ASGI"):
            response = await client.get("/timeline")

        with allure.step("Проверить событие в ответе"):
            assert response.status_code == 200
            assert len(response.json()) == 1
            assert response.json()[0]["kind"] == EventKind.STORED.value

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /timeline отдаёт события generated и pulled [INTEGRATION]")
    async def test_timeline_endpoint_new_kinds(
        self, app, client, collector: StatsCollector
    ):
        with allure.step("Подменить сборщик и записать новые события"):
            app.dependency_overrides[get_collector] = lambda: collector
            collector.record_generated(
                42, "agent-1", ServerTypes.TEST, at=0.0, seq=1
            )
            collector.record_pulled(
                42, "agent-1", ServerTypes.TEST, slot=0, at=1.0
            )

        with allure.step("Запросить GET /timeline через ASGI"):
            response = await client.get("/timeline")

        with allure.step("Проверить новые типы событий в ответе"):
            assert response.status_code == 200
            kinds = [event["kind"] for event in response.json()]
            assert kinds == [
                EventKind.GENERATED.value,
                EventKind.PULLED.value,
            ]

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Обработчик task_status отклоняет неизвестный статус [UNIT]")
    async def test_task_status_handler_rejects_unknown_status(
        self, collector: StatsCollector, task_status_payload_factory
    ):
        with allure.step("Собрать payload с неизвестным статусом"):
            payload = TaskStatusPayload.model_validate(
                task_status_payload_factory(status="flying")
            )

        with allure.step("Вызвать обработчик и ожидать HTTPException 422"):
            with pytest.raises(HTTPException) as exc_info:
                await task_status(payload, collector=collector)

        with allure.step("Проверить код ответа"):
            assert exc_info.value.status_code == 422
