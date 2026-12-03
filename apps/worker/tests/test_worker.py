import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest

from models import WorkerRegistration, WorkerStatus, WorkerStatusUpdate
from worker.enums import ServiceMode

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


def _detector(metric=None):
    """Собирает мок детектора, возвращающий заданную метрику аномалии."""
    detector = MagicMock()
    detector.check = MagicMock(return_value=metric)
    return detector


class TestWorker:
    @pytest.mark.unit
    @allure.title("Конструктор воркера сохраняет поля и убирает слеш из URL [UNIT]")
    def test_initial_state(self, worker_factory):
        with allure.step("Создать воркера с завершающим слешем у dispatcher_url"):
            detector = _detector()
            worker = worker_factory(
                worker_id=4,
                priority=2,
                service_mode=ServiceMode.REAL,
                detector=detector,
                dispatcher_url="http://dispatcher.test/",
                worker_url="http://worker.test",
            )

        with allure.step("Проверить поля и начальное состояние"):
            assert worker.busy is False
            assert worker._id == 4
            assert worker.id == 4
            assert worker._priority == 2
            assert worker._service_mode is ServiceMode.REAL
            assert worker._detector is detector
            assert worker._dispatcher_url == "http://dispatcher.test"
            assert worker._worker_url == "http://worker.test"
            assert worker._task is None

    @pytest.mark.unit
    @allure.title("Свойство id возвращает идентификатор воркера [UNIT]")
    def test_id_property_returns_worker_id(self, worker_factory):
        with allure.step("Создать воркера с заданным id"):
            worker = worker_factory(worker_id=42)

        with allure.step("Проверить значение свойства id"):
            assert worker.id == 42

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
    @allure.title("Режим EMULATED спит по Exp(ПЗ1) и берёт модельное время [UNIT]")
    async def test_serve_emulated_uses_model_time(
        self, worker_factory, fake_db_client, bid_factory
    ):
        with allure.step("Подготовить воркера в режиме EMULATED"):
            worker = worker_factory(
                mean_service_time=2.0,
                service_mode=ServiceMode.EMULATED,
                detector=_detector(None),
            )
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=15)

        with allure.step("Обслужить заявку с детерминированной выборкой"):
            with (
                patch("worker.worker.random.expovariate", return_value=0.5) as expo,
                patch("worker.worker.asyncio.sleep", new=AsyncMock()) as sleep,
                patch("worker.worker.monotonic", return_value=10.0),
            ):
                await worker._serve(bid)

        with allure.step("Проверить закон генерации и модельное время сна"):
            expo.assert_called_once_with(1.0 / 2.0)
            sleep.assert_awaited_once_with(0.5)

        with allure.step("Проверить запись в БД и отчёт с модельным временем"):
            fake_db_client.write.assert_awaited_once_with(bid)
            worker._report_idle.assert_awaited_once_with(15, pytest.approx(0.5))

        with allure.step("Проверить освобождение воркера"):
            assert worker.busy is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Режим HYBRID не быстрее Exp(ПЗ1) и берёт фактическое время [UNIT]")
    async def test_serve_hybrid_waits_out_remainder(
        self, worker_factory, fake_db_client, bid_factory
    ):
        with allure.step("Подготовить воркера в режиме HYBRID"):
            worker = worker_factory(
                mean_service_time=2.0,
                service_mode=ServiceMode.HYBRID,
                detector=_detector(None),
            )
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=16)

        with allure.step("Обслужить заявку, когда реальная работа короче выборки"):
            with (
                patch("worker.worker.random.expovariate", return_value=0.5),
                patch("worker.worker.asyncio.sleep", new=AsyncMock()) as sleep,
                patch(
                    "worker.worker.monotonic",
                    side_effect=[10.0, 10.2, 10.4],
                ),
            ):
                await worker._serve(bid)

        with allure.step("Проверить досыпание остатка модельного времени"):
            sleep.assert_awaited_once_with(pytest.approx(0.3))

        with allure.step("Проверить отчёт с фактическим временем обслуживания"):
            worker._report_idle.assert_awaited_once_with(16, pytest.approx(0.4))

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Режим REAL не спит и берёт фактическое время [UNIT]")
    async def test_serve_real_uses_actual_time(
        self, worker_factory, fake_db_client, bid_factory
    ):
        with allure.step("Подготовить воркера в режиме REAL"):
            worker = worker_factory(
                service_mode=ServiceMode.REAL,
                detector=_detector(None),
            )
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=17)

        with allure.step("Обслужить заявку с подменённым таймером"):
            with (
                patch("worker.worker.random.expovariate") as expo,
                patch("worker.worker.asyncio.sleep", new=AsyncMock()) as sleep,
                patch("worker.worker.monotonic", side_effect=[10.0, 10.7]),
            ):
                await worker._serve(bid)

        with allure.step("Проверить отсутствие выборки и сна"):
            expo.assert_not_called()
            sleep.assert_not_awaited()

        with allure.step("Проверить запись в БД и отчёт с фактическим временем"):
            fake_db_client.write.assert_awaited_once_with(bid)
            worker._report_idle.assert_awaited_once_with(17, pytest.approx(0.7))

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_process пишет заявку в БД и не ищет аномалию без неё [UNIT]")
    async def test_process_writes_and_skips_alert(
        self, worker_factory, fake_db_client, fake_alert_client, bid_factory
    ):
        with allure.step("Подготовить детектор без аномалии"):
            worker = worker_factory(
                db_client=fake_db_client,
                alerts_client=fake_alert_client,
                detector=_detector(None),
            )
            bid = bid_factory(id=30)

        with allure.step("Выполнить реальную обработку"):
            await worker._process(bid)

        with allure.step("Проверить запись метрик в БД"):
            fake_db_client.write.assert_awaited_once_with(bid)

        with allure.step("Проверить вызов детектора с источником и метриками"):
            worker._detector.check.assert_called_once_with(bid.source_name, bid.stats)

        with allure.step("Проверить отсутствие инцидента"):
            fake_alert_client.create_incident.assert_not_awaited()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_process создаёт инцидент по аномальной метрике [UNIT]")
    async def test_process_creates_incident(
        self, worker_factory, fake_db_client, fake_alert_client, bid_factory
    ):
        with allure.step("Подготовить детектор с аномалией cpu_load"):
            worker = worker_factory(
                db_client=fake_db_client,
                alerts_client=fake_alert_client,
                detector=_detector("cpu_load"),
            )
            bid = bid_factory(id=31)

        with allure.step("Выполнить реальную обработку"):
            await worker._process(bid)

        with allure.step("Проверить создание инцидента с метрикой"):
            fake_alert_client.create_incident.assert_awaited_once_with(bid, "cpu_load")

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Ошибка БД не мешает детектору и алерту [UNIT]")
    async def test_process_survives_db_error_but_alerts(
        self, worker_factory, fake_db_client, fake_alert_client, bid_factory
    ):
        with allure.step("Подготовить падающую запись в БД и аномалию"):
            fake_db_client.write.side_effect = _HTTP_ERROR
            worker = worker_factory(
                db_client=fake_db_client,
                alerts_client=fake_alert_client,
                detector=_detector("ram_load"),
            )
            bid = bid_factory(id=32)

        with allure.step("Выполнить обработку при ошибке БД"):
            with patch("worker.worker.logger") as logger:
                await worker._process(bid)

        with allure.step("Проверить warning об ошибке БД и создание инцидента"):
            messages = [call.args[0] for call in logger.warning.call_args_list]
            assert any("Failed to write" in message for message in messages)
            fake_alert_client.create_incident.assert_awaited_once_with(bid, "ram_load")

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_process переживает ошибку алерта [UNIT]")
    async def test_process_survives_alert_error(
        self, worker_factory, fake_db_client, fake_alert_client, bid_factory
    ):
        with allure.step("Подготовить аномалию с падающим PagerDuty"):
            fake_alert_client.create_incident.side_effect = _HTTP_ERROR
            worker = worker_factory(
                db_client=fake_db_client,
                alerts_client=fake_alert_client,
                detector=_detector("cpu_load"),
            )
            bid = bid_factory(id=33)

        with allure.step("Выполнить обработку при ошибке алерта"):
            with patch("worker.worker.logger") as logger:
                await worker._process(bid)

        with allure.step("Проверить warning и отсутствие исключения"):
            logger.warning.assert_called_once()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve освобождает воркер при ошибке БД и отчитывается idle [UNIT]")
    async def test_serve_reports_idle_on_db_error(
        self, worker_factory, fake_db_client, bid_factory
    ):
        with allure.step("Подготовить падающую БД и режим EMULATED"):
            fake_db_client.write.side_effect = _HTTP_ERROR
            worker = worker_factory(
                mean_service_time=1.0,
                service_mode=ServiceMode.EMULATED,
                db_client=fake_db_client,
                detector=_detector(None),
            )
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=34)

        with allure.step("Обслужить заявку при ошибке БД"):
            with (
                patch("worker.worker.random.expovariate", return_value=0.3),
                patch("worker.worker.asyncio.sleep", new=AsyncMock()),
                patch("worker.worker.monotonic", return_value=10.0),
                patch("worker.worker.logger") as logger,
            ):
                await worker._serve(bid)

        with allure.step("Проверить warning и отчёт об освобождении"):
            logger.warning.assert_called_once()
            worker._report_idle.assert_awaited_once_with(34, pytest.approx(0.3))

        with allure.step("Проверить освобождение воркера"):
            assert worker.busy is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve освобождает воркер при ошибке алерта [UNIT]")
    async def test_serve_reports_idle_on_alert_error(
        self, worker_factory, fake_alert_client, bid_factory
    ):
        with allure.step("Подготовить аномалию с падающим алертом"):
            fake_alert_client.create_incident.side_effect = _HTTP_ERROR
            worker = worker_factory(
                service_mode=ServiceMode.REAL,
                alerts_client=fake_alert_client,
                detector=_detector("cpu_load"),
            )
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=35)

        with allure.step("Обслужить заявку при ошибке алерта"):
            with (
                patch("worker.worker.monotonic", side_effect=[10.0, 10.4]),
                patch("worker.worker.logger") as logger,
            ):
                await worker._serve(bid)

        with allure.step("Проверить warning и отчёт об освобождении"):
            logger.warning.assert_called_once()
            worker._report_idle.assert_awaited_once_with(35, pytest.approx(0.4))

        with allure.step("Проверить освобождение воркера"):
            assert worker.busy is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve пробрасывает CancelledError и освобождает воркер [UNIT]")
    async def test_serve_propagates_cancelled_error(self, worker_factory, bid_factory):
        with allure.step("Подготовить отмену во время реальной работы"):
            worker = worker_factory(
                service_mode=ServiceMode.REAL,
                detector=_detector(None),
            )
            worker._process = AsyncMock(side_effect=asyncio.CancelledError)
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=36)

        with allure.step("Вызвать _serve и ожидать CancelledError"):
            with patch("worker.worker.monotonic", side_effect=[10.0, 10.3]):
                with pytest.raises(asyncio.CancelledError):
                    await worker._serve(bid)

        with allure.step("Проверить освобождение и отчёт об освобождении"):
            assert worker.busy is False
            worker._report_idle.assert_awaited_once()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve логирует неожиданную ошибку и отчитывается idle [UNIT]")
    async def test_serve_logs_unexpected_error(self, worker_factory, bid_factory):
        with allure.step("Подготовить исключение в реальной обработке"):
            worker = worker_factory(
                service_mode=ServiceMode.REAL,
                detector=_detector(None),
            )
            worker._process = AsyncMock(side_effect=RuntimeError("boom"))
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=37)

        with allure.step("Выполнить обработку при исключении"):
            with (
                patch("worker.worker.monotonic", side_effect=[10.0, 10.1]),
                patch("worker.worker.logger") as logger,
            ):
                await worker._serve(bid)

        with allure.step("Проверить запись error и отчёт об освобождении"):
            logger.error.assert_called_once()
            worker._report_idle.assert_awaited_once()

        with allure.step("Проверить освобождение воркера"):
            assert worker.busy is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("_serve не отчитывается idle для заявки без id [UNIT]")
    async def test_serve_skips_report_without_bid_id(
        self, worker_factory, bid_factory
    ):
        with allure.step("Подготовить заявку без id"):
            worker = worker_factory(
                service_mode=ServiceMode.REAL,
                detector=_detector(None),
            )
            worker._report_idle = AsyncMock()
            bid = bid_factory(id=None)

        with allure.step("Обслужить заявку без id"):
            with patch("worker.worker.monotonic", side_effect=[10.0, 10.2]):
                await worker._serve(bid)

        with allure.step("Проверить отсутствие отчёта и освобождение воркера"):
            worker._report_idle.assert_not_awaited()
            assert worker.busy is False

    @pytest.mark.unit
    @allure.title("_sample_service_time берёт выборку Exp(1/mean) [UNIT]")
    def test_sample_service_time_uses_exponential(self, worker_factory):
        with allure.step("Подготовить воркера со средним временем 4"):
            worker = worker_factory(mean_service_time=4.0)

        with allure.step("Получить выборку при подменённом expovariate"):
            with patch(
                "worker.worker.random.expovariate", return_value=0.25
            ) as expo:
                value = worker._sample_service_time()

        with allure.step("Проверить параметр распределения и результат"):
            expo.assert_called_once_with(1.0 / 4.0)
            assert value == pytest.approx(0.25)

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
