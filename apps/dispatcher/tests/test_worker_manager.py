from datetime import datetime, timedelta
from unittest.mock import patch

import allure
import httpx
import pytest

from buffer import BufferException
from dispatcher.models import WorkerStatus
from fixtures_dispatcher.dispatcher import FakeBuffer, FakeStatsClient


class TestWorkerManager:
    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("add_worker сортирует воркеров по priority и id [UNIT]")
    async def test_add_worker_sorts_by_priority_and_id(
        self, manager_factory, worker_factory, fake_buffer
    ):
        with allure.step("Подготовить менеджер и воркеров в произвольном порядке"):
            manager = manager_factory(buffer=fake_buffer)
            workers = [
                worker_factory(worker_id=2, priority=2),
                worker_factory(worker_id=1, priority=1),
                worker_factory(worker_id=3, priority=1),
            ]

        with allure.step("Зарегистрировать воркеров"):
            for worker in workers:
                await manager.add_worker(worker)

        with allure.step("Проверить порядок (priority, id)"):
            assert [(item.priority, item.id) for item in manager._workers] == [
                (1, 1),
                (1, 3),
                (2, 2),
            ]

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("add_worker идемпотентно игнорирует повторную регистрацию [UNIT]")
    async def test_add_worker_is_idempotent(
        self, manager_factory, worker_factory, fake_buffer
    ):
        with allure.step("Зарегистрировать воркера дважды"):
            manager = manager_factory(buffer=fake_buffer)
            worker = worker_factory(worker_id=1)
            await manager.add_worker(worker)
            await manager.add_worker(worker)

        with allure.step("Проверить, что воркер добавлен один раз"):
            assert manager._workers == [worker]

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Повторная регистрация занятого воркера не сбрасывает BUSY [UNIT]")
    async def test_add_worker_keeps_busy_status(
        self, manager_factory, worker_factory, fake_buffer, take_result_factory
    ):
        with allure.step("Подготовить занятого воркера с исходным контактом"):
            manager = manager_factory(buffer=fake_buffer)
            existing = worker_factory(
                worker_id=1, url="http://old.test", priority=3
            )
            existing.status = WorkerStatus.BUSY
            existing.current_bid = take_result_factory(slot=1, id=11).bid
            manager._workers.append(existing)

        with allure.step("Повторно зарегистрировать воркера с новым контактом"):
            renewed = worker_factory(
                worker_id=1, url="http://new.test", priority=1
            )
            await manager.add_worker(renewed)

        with allure.step("Проверить сохранение BUSY и обновление контакта"):
            assert manager._workers == [existing]
            assert existing.status is WorkerStatus.BUSY
            assert existing.url == "http://new.test"
            assert existing.priority == 1
            assert existing.current_bid is not None

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Повторная регистрация переводит UNAVAILABLE в IDLE [UNIT]")
    async def test_add_worker_recovers_unavailable_worker(
        self, manager_factory, worker_factory, fake_buffer
    ):
        with allure.step("Подготовить недоступного воркера"):
            manager = manager_factory(buffer=fake_buffer)
            existing = worker_factory(worker_id=2, priority=2)
            existing.status = WorkerStatus.UNAVAILABLE
            manager._workers.append(existing)

        with allure.step("Повторно зарегистрировать воркера"):
            renewed = worker_factory(
                worker_id=2, url="http://new.test", priority=1
            )
            await manager.add_worker(renewed)

        with allure.step("Проверить восстановление до IDLE и новый контакт"):
            assert manager._workers == [existing]
            assert existing.status is WorkerStatus.IDLE
            assert existing.url == "http://new.test"
            assert existing.priority == 1

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Свойство workers возвращает копию списка воркеров [UNIT]")
    async def test_workers_property_returns_copy(
        self, manager_factory, worker_factory, fake_buffer
    ):
        with allure.step("Зарегистрировать одного воркера"):
            manager = manager_factory(buffer=fake_buffer)
            worker = worker_factory(worker_id=1)
            await manager.add_worker(worker)

        with allure.step("Получить список воркеров и изменить его"):
            snapshot = manager.workers
            snapshot.append(worker_factory(worker_id=2))

        with allure.step("Проверить, что внутренний список не изменился"):
            assert manager._workers == [worker]
            assert manager.workers == [worker]
            assert manager.workers is not manager.workers

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Диспетчеризация выбирает свободного воркера с минимальным priority [UNIT]")
    async def test_dispatch_chooses_highest_priority_worker(
        self, manager_factory, worker_factory, take_result_factory
    ):
        with allure.step("Подготовить заявку и двух свободных воркеров"):
            taken = take_result_factory(slot=1, id=10)
            buffer = FakeBuffer(take_results=[taken])
            manager = manager_factory(buffer=buffer)
            high = worker_factory(worker_id=2, priority=1)
            low = worker_factory(worker_id=1, priority=2)
            manager._workers.extend([low, high])

        with allure.step("Запустить диспетчеризацию по событию буфера"):
            await manager.on_buffer_updated()

        with allure.step("Проверить выбор воркера с приоритетом 1"):
            high.push.assert_awaited_once_with(taken.bid)
            low.push.assert_not_awaited()

        with allure.step("Проверить состояние выбранного воркера"):
            assert high.status is WorkerStatus.BUSY
            assert high.current_bid is taken.bid
            assert high.current_slot == 1
            assert high.started_at is not None
            assert low.status is WorkerStatus.IDLE

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Пустой буфер не занимает свободного воркера [UNIT]")
    async def test_empty_buffer_keeps_worker_idle(
        self, manager_factory, worker_factory, fake_buffer
    ):
        with allure.step("Подготовить свободного воркера и пустой буфер"):
            manager = manager_factory(buffer=fake_buffer)
            worker = worker_factory()
            manager._workers.append(worker)

        with allure.step("Запустить диспетчеризацию"):
            await manager.on_buffer_updated()

        with allure.step("Проверить, что воркер свободен и push не вызывался"):
            assert worker.status is WorkerStatus.IDLE
            assert worker.current_bid is None
            worker.push.assert_not_awaited()
            assert fake_buffer.pull_calls == 1

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Без свободных воркеров заявка не извлекается из буфера [UNIT]")
    async def test_dispatch_does_not_pull_without_idle_workers(
        self, manager_factory, worker_factory, fake_buffer
    ):
        with allure.step("Подготовить занятого воркера"):
            manager = manager_factory(buffer=fake_buffer)
            worker = worker_factory()
            worker.status = WorkerStatus.BUSY
            manager._workers.append(worker)

        with allure.step("Запустить диспетчеризацию"):
            await manager.on_buffer_updated()

        with allure.step("Проверить, что буфер не опрашивался"):
            assert fake_buffer.pull_calls == 0
            worker.push.assert_not_awaited()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Успешная выдача заявки отправляет статистике taken [UNIT]")
    async def test_dispatch_sends_taken_status(
        self, manager_factory, worker_factory, fake_stats_client, take_result_factory
    ):
        with allure.step("Подготовить заявку и свободного воркера"):
            taken = take_result_factory(slot=2, id=12)
            buffer = FakeBuffer(take_results=[taken])
            manager = manager_factory(buffer=buffer, stats_client=fake_stats_client)
            worker = worker_factory(worker_id=3, priority=1)
            manager._workers.append(worker)

        with allure.step("Запустить диспетчеризацию"):
            await manager.on_buffer_updated()

        with allure.step("Проверить событие taken"):
            assert len(fake_stats_client.status_calls) == 1
            call = fake_stats_client.status_calls[0]
            assert call["bid"] is taken.bid
            assert call["status"] == "taken"
            assert call["worker_id"] == 3
            assert call["slot"] == 2
            assert call["duration"] >= 0
            assert isinstance(call["at"], datetime)

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Отказ воркера возвращает заявку в буфер [UNIT]")
    async def test_rejected_bid_is_requeued(
        self, manager_factory, worker_factory, fake_stats_client, take_result_factory
    ):
        with allure.step("Подготовить заявку, отказывающего воркера и успешный requeue"):
            taken = take_result_factory(slot=1, id=7)
            buffer = FakeBuffer(take_results=[taken], requeue_result=True)
            manager = manager_factory(buffer=buffer, stats_client=fake_stats_client)
            worker = worker_factory(push_result=False)
            manager._workers.append(worker)

        with allure.step("Запустить диспетчеризацию"):
            await manager.on_buffer_updated()

        with allure.step("Проверить возврат заявки в буфер"):
            assert buffer.requeue_calls == [taken.bid]

        with allure.step("Проверить, что воркер снят с работы и отказ не отправлен"):
            assert worker.status is WorkerStatus.UNAVAILABLE
            assert worker.current_bid is None
            assert fake_stats_client.reject_calls == []
            assert fake_stats_client.status_calls == []

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Полный буфер при requeue отправляет отказ и блокирует воркер [UNIT]")
    async def test_failed_requeue_sends_reject(
        self, manager_factory, worker_factory, fake_stats_client, take_result_factory
    ):
        with allure.step("Подготовить отказ воркера и полный буфер"):
            taken = take_result_factory(slot=1, id=7)
            buffer = FakeBuffer(take_results=[taken], requeue_result=False)
            manager = manager_factory(buffer=buffer, stats_client=fake_stats_client)
            worker = worker_factory(push_result=False)
            manager._workers.append(worker)

        with allure.step("Запустить диспетчеризацию"):
            await manager.on_buffer_updated()

        with allure.step("Проверить отправку отказа"):
            assert fake_stats_client.reject_calls == [taken.bid]

        with allure.step("Проверить, что воркер помечен недоступным"):
            assert worker.status is WorkerStatus.UNAVAILABLE
            assert worker.current_bid is None

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Ошибка requeue приводит к отправке отказа [UNIT]")
    async def test_requeue_error_sends_reject(
        self, manager_factory, worker_factory, fake_stats_client, take_result_factory
    ):
        with allure.step("Подготовить ошибку буфера при requeue"):
            taken = take_result_factory(slot=1, id=7)
            buffer = FakeBuffer(
                take_results=[taken],
                requeue_error=BufferException("redis down"),
            )
            manager = manager_factory(buffer=buffer, stats_client=fake_stats_client)
            worker = worker_factory(push_result=False)
            manager._workers.append(worker)

        with allure.step("Запустить диспетчеризацию"):
            await manager.on_buffer_updated()

        with allure.step("Проверить отправку отказа вместо requeue"):
            assert fake_stats_client.reject_calls == [taken.bid]
            assert worker.status is WorkerStatus.UNAVAILABLE

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Неожиданная ошибка push обрабатывается как отказ воркера [UNIT]")
    async def test_push_exception_is_treated_as_rejection(
        self, manager_factory, worker_factory, fake_stats_client, take_result_factory
    ):
        with allure.step("Подготовить воркера, падающего исключением"):
            taken = take_result_factory(slot=1, id=7)
            buffer = FakeBuffer(take_results=[taken], requeue_result=True)
            manager = manager_factory(buffer=buffer, stats_client=fake_stats_client)
            worker = worker_factory(push_error=RuntimeError("boom"))
            manager._workers.append(worker)

        with allure.step("Запустить диспетчеризацию"):
            await manager.on_buffer_updated()

        with allure.step("Проверить возврат заявки и снятие воркера с работы"):
            assert buffer.requeue_calls == [taken.bid]
            assert worker.status is WorkerStatus.UNAVAILABLE

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Ошибка buffer.pull не роняет диспетчеризацию [UNIT]")
    async def test_pull_error_stops_dispatch_loop(
        self, manager_factory, worker_factory, fake_buffer
    ):
        with allure.step("Подготовить буфер, падающий при pull"):
            fake_buffer.pull_error = BufferException("redis down")
            manager = manager_factory(buffer=fake_buffer)
            worker = worker_factory()
            manager._workers.append(worker)

        with allure.step("Запустить диспетчеризацию с подменённым логгером"):
            with patch("dispatcher.manager.logger") as logger:
                await manager.on_buffer_updated()

        with allure.step("Проверить запись ошибки и что воркер свободен"):
            logger.error.assert_called_once()
            assert worker.status is WorkerStatus.IDLE

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Ошибка отправки taken не мешает выдаче заявки [UNIT]")
    async def test_taken_status_error_is_ignored(
        self, manager_factory, worker_factory, take_result_factory
    ):
        with allure.step("Подготовить статистику, падающую на taken"):
            taken = take_result_factory(slot=1, id=7)
            buffer = FakeBuffer(take_results=[taken])
            stats = FakeStatsClient(status_error=httpx.ConnectError("stats down"))
            manager = manager_factory(buffer=buffer, stats_client=stats)
            worker = worker_factory(push_result=True)
            manager._workers.append(worker)

        with allure.step("Запустить диспетчеризацию с подменённым логгером"):
            with patch("dispatcher.manager.logger"):
                await manager.on_buffer_updated()

        with allure.step("Проверить, что заявка осталась у воркера"):
            assert worker.status is WorkerStatus.BUSY
            assert worker.current_bid is taken.bid

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("on_worker_free освобождает воркера и отправляет done [UNIT]")
    async def test_on_worker_free_completes_task(
        self, manager_factory, worker_factory, fake_stats_client, take_result_factory
    ):
        with allure.step("Выдать заявку воркеру"):
            taken = take_result_factory(slot=2, id=15)
            buffer = FakeBuffer(take_results=[taken])
            manager = manager_factory(buffer=buffer, stats_client=fake_stats_client)
            worker = worker_factory(worker_id=4)
            manager._workers.append(worker)
            await manager.on_buffer_updated()

        with allure.step("Сообщить об освобождении воркера"):
            result = await manager.on_worker_free(
                worker_id=4,
                task_id=15,
                t_service=2.5,
            )

        with allure.step("Проверить успешную обработку ответа"):
            assert result is True

        with allure.step("Проверить событие done"):
            assert len(fake_stats_client.status_calls) == 2
            done = fake_stats_client.status_calls[-1]
            assert done["bid"] is taken.bid
            assert done["status"] == "done"
            assert done["worker_id"] == 4
            assert done["slot"] == 2
            assert done["duration"] == 2.5

        with allure.step("Проверить освобождение воркера"):
            assert worker.status is WorkerStatus.IDLE
            assert worker.current_bid is None
            assert worker.current_slot is None
            assert worker.started_at is None

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("on_worker_free игнорирует устаревший task_id [UNIT]")
    async def test_on_worker_free_ignores_stale_task(
        self, manager_factory, worker_factory, fake_stats_client, take_result_factory
    ):
        with allure.step("Выдать воркеру заявку с id=15"):
            taken = take_result_factory(slot=1, id=15)
            buffer = FakeBuffer(take_results=[taken])
            manager = manager_factory(buffer=buffer, stats_client=fake_stats_client)
            worker = worker_factory(worker_id=4)
            manager._workers.append(worker)
            await manager.on_buffer_updated()
            fake_stats_client.status_calls.clear()

        with allure.step("Сообщить об устаревшей задаче"):
            result = await manager.on_worker_free(4, task_id=99, t_service=1.0)

        with allure.step("Проверить, что ответ проигнорирован"):
            assert result is False
            assert fake_stats_client.status_calls == []
            assert worker.status is WorkerStatus.BUSY
            assert worker.current_bid is taken.bid

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("on_worker_free отклоняет неизвестного воркера и пустую задачу [UNIT]")
    async def test_on_worker_free_rejects_unknown_worker(
        self, manager_factory
    ):
        with allure.step("Создать менеджер без воркеров"):
            manager = manager_factory()

        with allure.step("Сообщить о неизвестном воркере"):
            result = await manager.on_worker_free(99, task_id=1, t_service=0.1)

        with allure.step("Проверить отказ"):
            assert result is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("on_worker_free отклоняет свободного воркера без заявки [UNIT]")
    async def test_on_worker_free_rejects_idle_worker(
        self, manager_factory, worker_factory
    ):
        with allure.step("Подготовить свободного воркера без текущей заявки"):
            manager = manager_factory()
            worker = worker_factory(worker_id=2)
            manager._workers.append(worker)

        with allure.step("Сообщить об освобождении свободного воркера"):
            result = await manager.on_worker_free(2, task_id=1, t_service=0.1)

        with allure.step("Проверить отказ"):
            assert result is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("watchdog возвращает зависшую заявку и блокирует воркер [UNIT]")
    async def test_watchdog_reclaims_stale_task(
        self, manager_factory, worker_factory, take_result_factory
    ):
        with allure.step("Подготовить зависшего воркера"):
            taken = take_result_factory(slot=1, id=21)
            buffer = FakeBuffer(requeue_result=True)
            manager = manager_factory(buffer=buffer, task_timeout=10)
            worker = worker_factory(worker_id=1)
            worker.status = WorkerStatus.BUSY
            worker.current_bid = taken.bid
            worker.current_slot = taken.slot
            worker.started_at = datetime.now() - timedelta(seconds=30)
            manager._workers.append(worker)

        with allure.step("Запустить watchdog"):
            await manager.watchdog()

        with allure.step("Проверить возврат заявки в буфер"):
            assert buffer.requeue_calls == [taken.bid]

        with allure.step("Проверить недоступность воркера и очистку задачи"):
            assert worker.status is WorkerStatus.UNAVAILABLE
            assert worker.current_bid is None
            assert worker.current_slot is None

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("watchdog отправляет отказ, если зависшую заявку не удалось вернуть [UNIT]")
    async def test_watchdog_sends_reject_when_requeue_fails(
        self, manager_factory, worker_factory, fake_stats_client, take_result_factory
    ):
        with allure.step("Подготовить зависшего воркера и полный буфер"):
            taken = take_result_factory(slot=1, id=21)
            buffer = FakeBuffer(requeue_result=False)
            manager = manager_factory(
                buffer=buffer,
                stats_client=fake_stats_client,
                task_timeout=10,
            )
            worker = worker_factory()
            worker.status = WorkerStatus.BUSY
            worker.current_bid = taken.bid
            worker.started_at = datetime.now() - timedelta(seconds=30)
            manager._workers.append(worker)

        with allure.step("Запустить watchdog"):
            await manager.watchdog()

        with allure.step("Проверить отправку отказа"):
            assert fake_stats_client.reject_calls == [taken.bid]
            assert worker.status is WorkerStatus.UNAVAILABLE

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("watchdog не забирает заявку у воркера в пределах task_timeout [UNIT]")
    async def test_watchdog_keeps_fresh_task(
        self, manager_factory, worker_factory, take_result_factory
    ):
        with allure.step("Подготовить воркера с недавно начатой задачей"):
            taken = take_result_factory(slot=1, id=21)
            buffer = FakeBuffer()
            manager = manager_factory(buffer=buffer, task_timeout=60)
            worker = worker_factory()
            worker.status = WorkerStatus.BUSY
            worker.current_bid = taken.bid
            worker.started_at = datetime.now()
            manager._workers.append(worker)

        with allure.step("Запустить watchdog"):
            await manager.watchdog()

        with allure.step("Проверить, что задача не возвращена"):
            assert buffer.requeue_calls == []
            assert worker.status is WorkerStatus.BUSY
            assert worker.current_bid is taken.bid

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("watchdog выдаёт заявку свободному воркеру [UNIT]")
    async def test_watchdog_dispatches_idle_worker(
        self, manager_factory, worker_factory, take_result_factory
    ):
        with allure.step("Подготовить заявку и свободного воркера"):
            taken = take_result_factory(slot=1, id=21)
            buffer = FakeBuffer(take_results=[taken])
            manager = manager_factory(buffer=buffer)
            worker = worker_factory()
            manager._workers.append(worker)

        with allure.step("Запустить watchdog"):
            await manager.watchdog()

        with allure.step("Проверить выдачу заявки"):
            worker.push.assert_awaited_once_with(taken.bid)
            assert worker.status is WorkerStatus.BUSY

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Ошибка статистики при освобождении не влияет на результат [UNIT]")
    async def test_on_worker_free_ignores_stats_error(
        self, manager_factory, worker_factory, take_result_factory
    ):
        with allure.step("Подготовить статистику, падающую на done"):
            taken = take_result_factory(slot=1, id=15)
            buffer = FakeBuffer(take_results=[taken])
            stats = FakeStatsClient(status_error=httpx.ConnectError("stats down"))
            manager = manager_factory(buffer=buffer, stats_client=stats)
            worker = worker_factory()
            manager._workers.append(worker)
            await manager.on_buffer_updated()

        with allure.step("Сообщить об освобождении воркера"):
            with patch("dispatcher.manager.logger"):
                result = await manager.on_worker_free(1, task_id=15, t_service=0.5)

        with allure.step("Проверить, что ответ всё равно принят"):
            assert result is True
            assert worker.status is WorkerStatus.IDLE
