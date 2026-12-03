import asyncio
from datetime import datetime
from typing import Optional

from httpx import HTTPError

from buffer import Buffer, BufferException
from models import Bid, TakeResult

from dispatcher.config import logger
from dispatcher.models import WorkerStatus
from dispatcher.stats import DispatcherStatsClient
from dispatcher.worker import WorkerClient


class WorkerManager:
    """Единственный диспетчер выбора: постановка заявок на свободные воркеры"""

    def __init__(
        self,
        buffer: Buffer,
        stats_client: DispatcherStatsClient,
        watchdog_interval: float,
        task_timeout: float,
    ) -> None:
        self._workers: list[WorkerClient] = []
        self._buffer = buffer
        self._stats_client = stats_client
        self._lock = asyncio.Lock()
        self._watchdog_interval = watchdog_interval
        self._task_timeout = task_timeout

    async def add_worker(self, worker: WorkerClient) -> None:
        """Регистрирует воркера и пытается сразу отдать ему заявку"""
        async with self._lock:
            existing = self._get_by_id(worker.id)
            if existing is None:
                self._workers.append(worker)
            else:
                # Повторная регистрация: воркер жив, обновляем контакт.
                # BUSY не сбрасываем, иначе можно поставить заявку занятому.
                existing.update_contact(worker.url, worker.priority)
                if existing.status == WorkerStatus.UNAVAILABLE:
                    existing.status = WorkerStatus.IDLE
            self._workers.sort(key=lambda item: (item.priority, item.id))

        await self._try_dispatch()

    @property
    def workers(self) -> list[WorkerClient]:
        """Список зарегистрированных воркеров для диагностики"""
        return list(self._workers)

    async def on_buffer_updated(self) -> None:
        """Триггер Б1: в буфере появилась новая заявка"""
        await self._try_dispatch()

    async def on_worker_free(
        self,
        worker_id: int,
        task_id: int,
        t_service: float,
    ) -> bool:
        """
        Триггер Б2: воркер освободился

        Returns:
            bool: True, если ответ относится к текущей заявке воркера
        """
        async with self._lock:
            worker = self._get_by_id(worker_id)
            if worker is None or worker.current_bid is None:
                return False
            if worker.current_bid.id != task_id:
                logger.warning(
                    f'Ignoring stale task {task_id} from worker {worker_id}: '
                    f'current task is {worker.current_bid.id}'
                )
                return False

            bid = worker.current_bid
            slot = worker.current_slot
            self._release(worker, available=True)

        await self._notify_status(
            bid=bid,
            status='done',
            worker_id=worker_id,
            slot=slot,
            duration=t_service,
            at=datetime.now(),
        )
        await self._try_dispatch()
        return True

    async def watchdog(self) -> None:
        """Триггер watchdog: возвращает зависшие заявки и страхует от потери Pub/Sub"""
        async with self._lock:
            await self._reclaim_stale()
            await self._dispatch_loop()

    async def _try_dispatch(self) -> None:
        """Единая идемпотентная точка входа для всех триггеров"""
        async with self._lock:
            await self._dispatch_loop()

    async def _dispatch_loop(self) -> None:
        while True:
            worker = self._get_worker()
            if worker is None:
                return

            try:
                taken = await self._buffer.pull()
            except BufferException as err:
                logger.error(f'Failed to pull a bid from the buffer: {err}')
                return

            if taken is None:
                return

            await self._push(worker, taken)

    async def _push(self, worker: WorkerClient, taken: TakeResult) -> None:
        bid = taken.bid
        worker.status = WorkerStatus.BUSY
        worker.current_bid = bid
        worker.current_slot = taken.slot
        worker.started_at = datetime.now()

        try:
            accepted = await worker.push(bid)
        except Exception as err:  # noqa: BLE001 - воркер не должен ронять диспетчер
            logger.error(f'Unexpected error while pushing to worker {worker.id}: {err}')
            accepted = False

        if accepted:
            await self._notify_status(
                bid=bid,
                status='taken',
                worker_id=worker.id,
                slot=taken.slot,
                duration=self._wait_time(bid),
                at=datetime.now(),
            )
            return

        await self._requeue_or_reject(bid)
        self._release(worker, available=False)

    async def _requeue_or_reject(self, bid: Bid) -> None:
        try:
            stored = await self._buffer.requeue(bid)
        except BufferException as err:
            logger.error(f'Failed to requeue bid {bid.id}: {err}')
            stored = False

        if not stored:
            await self._notify_reject(bid)

    async def _reclaim_stale(self) -> None:
        now = datetime.now()
        for worker in self._workers:
            if worker.status != WorkerStatus.BUSY or worker.started_at is None:
                continue
            busy_time = (now - worker.started_at).total_seconds()
            if busy_time <= self._task_timeout:
                continue

            bid = worker.current_bid
            logger.warning(
                f'Worker {worker.id} exceeded task timeout ({busy_time:.1f}s)'
            )
            if bid is not None:
                await self._requeue_or_reject(bid)
            worker.status = WorkerStatus.UNAVAILABLE
            self._clear_task(worker)

    def _get_worker(self) -> Optional[WorkerClient]:
        """Д2П1: первый свободный воркер по возрастанию priority"""
        idle = (worker for worker in self._workers if worker.status == WorkerStatus.IDLE)
        return min(idle, key=lambda item: (item.priority, item.id), default=None)

    def _get_by_id(self, worker_id: int) -> Optional[WorkerClient]:
        return next(
            (worker for worker in self._workers if worker.id == worker_id),
            None,
        )

    def _release(self, worker: WorkerClient, available: bool) -> None:
        worker.status = WorkerStatus.IDLE if available else WorkerStatus.UNAVAILABLE
        self._clear_task(worker)

    @staticmethod
    def _clear_task(worker: WorkerClient) -> None:
        worker.current_bid = None
        worker.current_slot = None
        worker.started_at = None

    @staticmethod
    def _wait_time(bid: Bid) -> float:
        return max(0.0, (datetime.now() - bid.time_in).total_seconds())

    async def _notify_status(
        self,
        bid: Bid,
        status: str,
        worker_id: int,
        slot: Optional[int],
        duration: float,
        at: datetime,
    ) -> None:
        try:
            await self._stats_client.send_task_status(
                bid=bid,
                status=status,
                worker_id=worker_id,
                slot=slot,
                duration=duration,
                at=at,
            )
        except HTTPError as err:
            logger.warning(f'Failed to send task status to stats: {err}')

    async def _notify_reject(self, bid: Bid) -> None:
        try:
            await self._stats_client.send_reject(bid)
        except HTTPError as err:
            logger.warning(f'Failed to send reject webhook to stats: {err}')
