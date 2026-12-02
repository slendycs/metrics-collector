import allure
import httpx
import pytest

from models import WorkerBidDTO
from worker.clients.alerts import AlertClient
from worker.clients.timeseries import TimeSeriesDbClient
from worker.config import get_worker
from worker.main import app
from worker.worker import Worker


class TestWorkerServiceIntegration:
    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title(
        "Полный цикл /process записывает метрики и освобождает воркер [INTEGRATION]"
    )
    async def test_full_process_cycle(self, http_server, bid_factory):
        with allure.step("Направить клиентов воркера на локальный HTTP-сервер"):
            host, port = http_server.server_address[:2]
            base_url = f"http://{host}:{port}"
            worker = Worker(
                worker_id=1,
                priority=1,
                mean_service_time=0.001,
                anomaly_prob=0.0,
                dispatcher_url=base_url,
                worker_url="http://worker.test",
                db_client=TimeSeriesDbClient(base_url),
                alerts_client=AlertClient(""),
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

        with allure.step("Проверить регистрацию, запись в БД и отчёт об освобождении"):
            assert "/register" in paths
            assert "/write" in paths
            assert "/update-status" in paths

        with allure.step("Проверить id в записанной заявке"):
            write_request = next(
                request
                for request in http_server.requests
                if request["path"] == "/write"
            )
            assert write_request["json"]["id"] == 77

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
