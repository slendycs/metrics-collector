import allure
import httpx
import pytest

from models import WorkerBidDTO
from worker.anomaly import AnomalyDetector
from worker.clients.alerts import AlertClient
from worker.clients.timeseries import TimeSeriesDbClient
from worker.config import get_worker
from worker.enums import AnomalyMode, ServiceMode
from worker.main import app
from worker.worker import Worker


class TestWorkerServiceIntegration:
    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title(
        "Цикл /process пишет line protocol и создаёт инцидент через HTTP [INTEGRATION]"
    )
    async def test_full_process_cycle(self, http_server, bid_factory):
        with allure.step("Направить клиентов и диспетчер на локальный HTTP-сервер"):
            host, port = http_server.server_address[:2]
            base_url = f"http://{host}:{port}"
            detector = AnomalyDetector(
                mode=AnomalyMode.PROBABILISTIC,
                probability=1.0,
                cpu_threshold=90.0,
                ram_threshold=90.0,
                sigma=3.0,
                window=20,
                min_samples=5,
            )
            worker = Worker(
                worker_id=1,
                priority=1,
                mean_service_time=0.001,
                service_mode=ServiceMode.REAL,
                dispatcher_url=base_url,
                worker_url="http://worker.test",
                db_client=TimeSeriesDbClient(
                    base_url, token="tok", org="metrics", bucket="metrics"
                ),
                alerts_client=AlertClient(base_url + "/v2/enqueue", routing_key="rk"),
                detector=detector,
            )

        with allure.step("Зарегистрировать воркера в диспетчере"):
            await worker.register()

        with allure.step("Отправить заявку через ASGI-приложение"):
            app.dependency_overrides[get_worker] = lambda: worker
            try:
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://worker.test"
                ) as client:
                    response = await client.post(
                        "/process",
                        json=WorkerBidDTO.model_validate(
                            bid_factory(id=77)
                        ).model_dump(mode="json"),
                    )
            finally:
                app.dependency_overrides.pop(get_worker, None)

        with allure.step("Проверить приём заявки с 202"):
            assert response.status_code == 202

        with allure.step("Дождаться фоновой обработки"):
            assert worker._task is not None
            await worker._task

        with allure.step("Собрать пути запросов, полученных сервером"):
            paths = [request["path"] for request in http_server.requests]

        with allure.step("Проверить регистрацию и отчёт об освобождении"):
            assert "/register" in paths
            assert "/update-status" in paths

        with allure.step("Проверить запись метрик в InfluxDB по HTTP"):
            write_request = next(
                request
                for request in http_server.requests
                if str(request["path"]).startswith("/api/v2/write")
            )
            assert "org=metrics" in str(write_request["path"])
            assert "bucket=metrics" in str(write_request["path"])
            body = write_request["body"]
            assert isinstance(body, str)
            assert body.startswith("server_metrics,source=agent-1,source_type=test ")
            assert "cpu_load=12.5" in body
            assert "ram_load=43.2" in body

        with allure.step("Проверить создание инцидента PagerDuty по HTTP"):
            alert_request = next(
                request
                for request in http_server.requests
                if request["path"] == "/v2/enqueue"
            )
            payload = alert_request["json"]
            assert payload["event_action"] == "trigger"
            assert payload["dedup_key"] == "metrics-77"
            assert payload["payload"]["severity"] == "warning"

        with allure.step("Проверить task_id в отчёте об освобождении"):
            status_request = next(
                request
                for request in http_server.requests
                if request["path"] == "/update-status"
            )
            assert status_request["json"]["task_id"] == 77
            assert status_request["json"]["status"] == "IDLE"

        with allure.step("Проверить, что воркер освободился"):
            assert worker.busy is False
