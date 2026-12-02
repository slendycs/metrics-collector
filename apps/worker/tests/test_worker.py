import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest

from models import WorkerRegistration, WorkerStatus, WorkerStatusUpdate

_HTTP_ERROR = httpx.HTTPStatusError(
    "500 Server Error",
    request=httpx.Request("POST", "http://test"),
    response=httpx.Response(500),
)


def _mock_http_client(response):
    """Собирает мок AsyncClient, поддерживающий async with и post."""
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=response)
    return client


class TestWorker:
    @pytest.mark.unit
    @allure.title("Конструктор воркера сохраняет поля и убирает слеш из URL [UNIT]")
    def test_initial_state(self, worker_factory):
        with allure.step("Создать воркера с завершающим слешем у dispatcher_url"):
            worker = worker_factory(
                worker_id=4,
                priority=2,
                dispatcher_url="http://dispatcher.test/",
                worker_url="http://worker.test",
            )

        with allure.step("Проверить поля и начальное состояние"):
            assert worker.busy is False
            assert worker._id == 4
            assert worker._priority == 2
            assert worker._dispatcher_url == "http://dispatcher.test"
            assert worker._worker_url == "http://worker.test"
            assert worker._task is None

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("register отправляет WorkerRegistration на /register [UNIT]")
    async def test_register_sends_payload(self, worker_factory):
        with allure.step("Подготовить воркера и успешный ответ диспетчера"):
            response = MagicMock()
            client = _mock_http_client(response)
            worker = worker_factory(
                worker_id=6,
                priority=3,
                dispatcher_url="http://dispatcher.test",
                worker_url="http://worker.test",
            )

        with allure.step("Зарегистрировать воркера"):
            with patch(
                "worker.worker.AsyncClient", return_value=client
            ) as client_cls:
                await worker.register()

        with allure.step("Проверить создание клиента с таймаутом 5 секунд"):
            client_cls.assert_called_once_with(timeout=5.0)

        with allure.step("Проверить URL и payload регистрации"):
            expected = WorkerRegistration(
                worker_id=6,
                url="http://worker.test",
                priority=3,
            ).model_dump(mode="json")
            client.post.assert_awaited_once_with(
                "http://dispatcher.test/register", json=expected
            )

        with allure.step("Проверить проверку кода ответа"):
            response.raise_for_status.assert_called_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("register пробрасывает HTTPError от диспетчера [UNIT]")
    async def test_register_propagates_http_error(self, worker_factory):
        with allure.step("Подготовить ответ, падающий raise_for_status"):
            response = MagicMock()
            response.raise_for_status.side_effect = _HTTP_ERROR
            client = _mock_http_client(response)
            worker = worker_factory()

        with allure.step("Зарегистрировать воркера и ожидать HTTPError"):
            with patch("worker.worker.AsyncClient", return_value=client):
                with pytest.raises(httpx.HTTPError):
                    await worker.register()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("run помечает воркер занятым и создаёт фоновую задачу [UNIT]")
    async def test_run_starts_background_task(self, worker_factory, bid_factory):
        with allure.step("Подготовить воркера с удерживаемой обработкой"):
            worker = worker_factory()
            gate = asyncio.Event()

            async def fake_serve(bid):
                await gate.wait()

            worker._serve = fake_serve
            bid = bid_factory(id=1)

        with allure.step("Запустить обработку заявки"):
            worker.run(bid)

        with allure.step("Проверить состояние занятости и созданную задачу"):
            assert worker.busy is True
            assert isinstance(worker._task, asyncio.Task)

        with allure.step("Отпустить обработку и дождаться завершения"):
            gate.set()
            await worker._task

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("shutdown отменяет активную задачу обработки [UNIT]")
    async def test_shutdown_cancels_task(self, worker_factory, bid_factory):
        with allure.step("Запустить бесконечную обработку"):
            worker = worker_factory()
            never = asyncio.Event()

            async def endless(bid):
                await never.wait()

            worker._serve = endless
            worker.run(bid_factory(id=1))
            task = worker._task

        with allure.step("Остановить воркер"):
            await worker.shutdown()

        with allure.step("Проверить отмену и завершение задачи"):
            assert task is not None
            assert task.cancelled()
            assert task.done()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve пишет заявку в БД и отчитывается об освобождении [UNIT]")
    async def test_serve_success_reports_idle(
        self, worker_factory, fake_db_client, fake_alert_client, bid_factory
    ):
        with allure.step("Подготовить успешную обработку без аномалии"):
            worker = worker_factory(
                db_client=fake_db_client,
                alerts_client=fake_alert_client,
            )
            worker._emulate_service = AsyncMock(return_value=0.7)
            worker._is_anomaly = MagicMock(return_value=False)
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=15)

        with allure.step("Выполнить обработку заявки"):
            await worker._serve(bid)

        with allure.step("Проверить запись в БД и отчёт об освобождении"):
            fake_db_client.write.assert_awaited_once_with(bid)
            worker._report_idle.assert_awaited_once_with(bid.id, pytest.approx(0.7))

        with allure.step("Проверить, что воркер освободился и инцидент не создавался"):
            assert worker.busy is False
            fake_alert_client.create_incident.assert_not_awaited()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve создаёт инцидент с аномальной метрикой [UNIT]")
    async def test_serve_creates_incident_on_anomaly(
        self, worker_factory, fake_db_client, fake_alert_client, bid_factory
    ):
        with allure.step("Подготовить аномальную обработку"):
            worker = worker_factory(
                db_client=fake_db_client,
                alerts_client=fake_alert_client,
            )
            worker._emulate_service = AsyncMock(return_value=0.2)
            worker._is_anomaly = MagicMock(return_value=True)
            worker._anomaly_metric = MagicMock(return_value="ram_load")
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=16)

        with allure.step("Выполнить обработку заявки"):
            await worker._serve(bid)

        with allure.step("Проверить создание инцидента с выбранной метрикой"):
            fake_alert_client.create_incident.assert_awaited_once_with(bid, "ram_load")

        with allure.step("Проверить отчёт об освобождении"):
            worker._report_idle.assert_awaited_once_with(bid.id, pytest.approx(0.2))

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve переживает ошибку записи в БД и отчитывается idle [UNIT]")
    async def test_serve_survives_db_error(
        self, worker_factory, fake_db_client, fake_alert_client, bid_factory
    ):
        with allure.step("Подготовить БД, падающую на записи"):
            fake_db_client.write.side_effect = _HTTP_ERROR
            worker = worker_factory(
                db_client=fake_db_client,
                alerts_client=fake_alert_client,
            )
            worker._emulate_service = AsyncMock(return_value=0.3)
            worker._is_anomaly = MagicMock(return_value=False)
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=17)

        with allure.step("Выполнить обработку при ошибке БД"):
            with patch("worker.worker.logger") as logger:
                await worker._serve(bid)

        with allure.step("Проверить warning и отчёт об освобождении"):
            logger.warning.assert_called_once()
            worker._report_idle.assert_awaited_once_with(bid.id, pytest.approx(0.3))

        with allure.step("Проверить освобождение воркера"):
            assert worker.busy is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve переживает ошибку алерта и отчитывается idle [UNIT]")
    async def test_serve_survives_alert_error(
        self, worker_factory, fake_db_client, fake_alert_client, bid_factory
    ):
        with allure.step("Подготовить аномалию с падающим PagerDuty"):
            fake_alert_client.create_incident.side_effect = _HTTP_ERROR
            worker = worker_factory(
                db_client=fake_db_client,
                alerts_client=fake_alert_client,
            )
            worker._emulate_service = AsyncMock(return_value=0.4)
            worker._is_anomaly = MagicMock(return_value=True)
            worker._anomaly_metric = MagicMock(return_value="cpu_load")
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=18)

        with allure.step("Выполнить обработку при ошибке алерта"):
            with patch("worker.worker.logger") as logger:
                await worker._serve(bid)

        with allure.step("Проверить warning и отчёт об освобождении"):
            logger.warning.assert_called_once()
            worker._report_idle.assert_awaited_once_with(bid.id, pytest.approx(0.4))

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve пробрасывает CancelledError и освобождает воркер [UNIT]")
    async def test_serve_propagates_cancelled_error(
        self, worker_factory, bid_factory
    ):
        with allure.step("Подготовить отмену во время обслуживания"):
            worker = worker_factory()
            worker._emulate_service = AsyncMock(side_effect=asyncio.CancelledError)
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=19)

        with allure.step("Вызвать _serve и ожидать CancelledError"):
            with pytest.raises(asyncio.CancelledError):
                await worker._serve(bid)

        with allure.step("Проверить освобождение и отчёт об освобождении"):
            assert worker.busy is False
            worker._report_idle.assert_awaited_once()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve логирует неожиданную ошибку и отчитывается idle [UNIT]")
    async def test_serve_logs_unexpected_error(
        self, worker_factory, bid_factory
    ):
        with allure.step("Подготовить исключение в эмуляции обслуживания"):
            worker = worker_factory()
            worker._emulate_service = AsyncMock(side_effect=RuntimeError("boom"))
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=20)

        with allure.step("Выполнить обработку при исключении"):
            with patch("worker.worker.logger") as logger:
                await worker._serve(bid)

        with allure.step("Проверить запись error и отчёт об освобождении"):
            logger.error.assert_called_once()
            worker._report_idle.assert_awaited_once()

        with allure.step("Проверить освобождение воркера"):
            assert worker.busy is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_emulate_service спит по закону Exp(ПЗ1) и возвращает время [UNIT]")
    async def test_emulate_service_uses_exponential_delay(self, worker_factory):
        with allure.step("Подготовить детерминированные задержку и время"):
            worker = worker_factory(mean_service_time=2.0)

        with allure.step("Выполнить эмуляцию обслуживания"):
            with (
                patch("worker.worker.random.expovariate", return_value=0.5) as expo,
                patch("worker.worker.asyncio.sleep", new=AsyncMock()) as sleep,
                patch("worker.worker.monotonic", side_effect=[10.0, 10.3]),
            ):
                elapsed = await worker._emulate_service()

        with allure.step("Проверить параметр распределения и длительность сна"):
            expo.assert_called_once_with(1.0 / 2.0)
            sleep.assert_awaited_once_with(0.5)

        with allure.step("Проверить измеренную длительность"):
            assert elapsed == pytest.approx(0.3)

    @pytest.mark.unit
    @allure.title("_is_anomaly сравнивает random с anomaly_prob {prob} [UNIT]")
    @pytest.mark.parametrize(
        ("prob", "random_value", "expected"),
        [
            pytest.param(0.5, 0.49, True, id="below-threshold"),
            pytest.param(0.5, 0.5, False, id="equal-threshold"),
            pytest.param(0.0, 0.0, False, id="zero-prob"),
            pytest.param(1.0, 0.99, True, id="full-prob"),
        ],
    )
    def test_is_anomaly_boundaries(self, worker_factory, prob, random_value, expected):
        with allure.step("Подготовить воркера и значение random"):
            worker = worker_factory(anomaly_prob=prob)

        with allure.step("Сравнить результат _is_anomaly"):
            with patch("worker.worker.random.random", return_value=random_value):
                assert worker._is_anomaly(MagicMock()) is expected

    @pytest.mark.unit
    @allure.title("_anomaly_metric выбирает {expected} по максимальной нагрузке [UNIT]")
    @pytest.mark.parametrize(
        ("cpu_load", "ram_load", "expected"),
        [
            pytest.param(80.0, 40.0, "cpu_load", id="cpu-higher"),
            pytest.param(10.0, 90.0, "ram_load", id="ram-higher"),
            pytest.param(50.0, 50.0, "cpu_load", id="equal-prefers-cpu"),
        ],
    )
    def test_anomaly_metric(
        self, worker_factory, metrics_factory, cpu_load, ram_load, expected
    ):
        with allure.step("Подготовить метрики с заданными нагрузками"):
            worker = worker_factory()
            metrics = metrics_factory(cpu_load=cpu_load, ram_load=ram_load)

        with allure.step("Определить аномальную метрику"):
            metric = worker._anomaly_metric(metrics)

        with allure.step("Проверить выбранную метрику"):
            assert metric == expected

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_report_idle отправляет WorkerStatusUpdate на /update-status [UNIT]")
    async def test_report_idle_sends_payload(self, worker_factory):
        with allure.step("Подготовить воркера и успешный ответ"):
            response = MagicMock()
            client = _mock_http_client(response)
            worker = worker_factory(worker_id=6, dispatcher_url="http://dispatcher.test")

        with allure.step("Отправить отчёт об освобождении"):
            with patch(
                "worker.worker.AsyncClient", return_value=client
            ) as client_cls:
                await worker._report_idle(task_id=21, t_service=1.5)

        with allure.step("Проверить создание клиента с таймаутом 5 секунд"):
            client_cls.assert_called_once_with(timeout=5.0)

        with allure.step("Проверить URL и payload статуса"):
            expected = WorkerStatusUpdate(
                worker_id=6,
                task_id=21,
                status=WorkerStatus.IDLE,
                t_service=1.5,
            ).model_dump(mode="json")
            client.post.assert_awaited_once_with(
                "http://dispatcher.test/update-status", json=expected
            )

        with allure.step("Проверить проверку кода ответа"):
            response.raise_for_status.assert_called_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_report_idle логирует HTTPError и не пробрасывает его [UNIT]")
    async def test_report_idle_swallows_http_error(self, worker_factory):
        with allure.step("Подготовить ответ, падающий raise_for_status"):
            response = MagicMock()
            response.raise_for_status.side_effect = _HTTP_ERROR
            client = _mock_http_client(response)
            worker = worker_factory()

        with allure.step("Отправить отчёт и не получить исключения"):
            with (
                patch("worker.worker.AsyncClient", return_value=client),
                patch("worker.worker.logger") as logger,
            ):
                await worker._report_idle(task_id=21, t_service=1.0)

        with allure.step("Проверить warning в логе"):
            logger.warning.assert_called_once()
