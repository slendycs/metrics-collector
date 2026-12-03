import asyncio
import random
from time import monotonic
from typing import Optional

from httpx import AsyncClient, HTTPError

from models import Bid, WorkerRegistration, WorkerStatus, WorkerStatusUpdate

from worker.anomaly import AnomalyDetector
from worker.clients.alerts import AlertClient
from worker.clients.timeseries import TimeSeriesDbClient
from worker.config.logger import logger
from worker.enums import ServiceMode


class Worker:
    """Воркер-прибор: принимает заявку, обслуживает её и освобождается"""

    _REGISTER_ENDPOINT: str = '/register'
    _UPDATE_STATUS_ENDPOINT: str = '/update-status'
    _REQUEST_TIMEOUT: float = 5.0

    def __init__(
        self,
        worker_id: int,
        priority: int,
        mean_service_time: float,
        service_mode: ServiceMode,
        dispatcher_url: str,
        worker_url: str,
        db_client: TimeSeriesDbClient,
        alerts_client: AlertClient,
        detector: AnomalyDetector,
    ) -> None:
        self._id = worker_id
        self._priority = priority
        self._mean_service_time = mean_service_time
        self._service_mode = service_mode
        self._dispatcher_url = dispatcher_url.rstrip('/')
        self._worker_url = worker_url
        self._db = db_client
        self._alerts = alerts_client
        self._detector = detector
        self._busy = False
        self._task: Optional[asyncio.Task] = None

    @property
    def busy(self) -> bool:
        """Занят ли воркер обработкой заявки"""
        return self._busy

    @property
    def id(self) -> int:
        """Идентификатор воркера"""
        return self._id

    async def register(self) -> None:
        """
        Регистрируется в диспетчере

        Raises:
            HTTPError: При ошибках сети или не-2xx ответе диспетчера
        """
        payload = WorkerRegistration(
            worker_id=self._id,
            url=self._worker_url,
            priority=self._priority,
        ).model_dump(mode='json')

        async with AsyncClient(timeout=self._REQUEST_TIMEOUT) as client:
            response = await client.post(
                self._dispatcher_url + self._REGISTER_ENDPOINT,
                json=payload,
            )
            response.raise_for_status()
        logger.debug(
            f'Worker {self._id} registered with priority {self._priority}'
        )

    def run(self, bid: Bid) -> None:
        """Принимает заявку и запускает обработку в фоне"""
        self._busy = True
        self._task = asyncio.create_task(self._serve(bid))

    async def shutdown(self) -> None:
        """Останавливает текущую обработку при завершении приложения"""
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _serve(self, bid: Bid) -> None:
        """Обслуживает заявку в соответствии с выбранным режимом"""
        started = monotonic()
        target = 0.0
        t_service = 0.0
        try:
            if self._service_mode in (ServiceMode.EMULATED, ServiceMode.HYBRID):
                target = self._sample_service_time()

            if self._service_mode == ServiceMode.EMULATED:
                # ПЗ1: модельное время обслуживания, реальная работа — после него
                await asyncio.sleep(target)

            await self._process(bid)

            if self._service_mode == ServiceMode.HYBRID:
                # Реальная работа, но не быстрее выборки Exp(ПЗ1)
                elapsed = monotonic() - started
                if elapsed < target:
                    await asyncio.sleep(target - elapsed)

            if self._service_mode == ServiceMode.EMULATED:
                t_service = target
            else:
                t_service = max(0.0, monotonic() - started)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - воркер не должен падать
            logger.error(f'Failed to process bid {bid.id}: {err}')
        finally:
            self._busy = False
            duration = t_service or max(0.0, monotonic() - started)
            if bid.id is not None:
                await self._report_idle(bid.id, duration)

    async def _process(self, bid: Bid) -> None:
        """Реальная работа: запись метрик, поиск аномалии, создание инцидента"""
        try:
            await self._db.write(bid)
        except HTTPError as err:
            logger.warning(f'Failed to write bid {bid.id} to time series DB: {err}')

        metric = self._detector.check(bid.source_name, bid.stats)
        if metric is None:
            return

        try:
            incident_id = await self._alerts.create_incident(bid, metric)
            logger.warning(
                f'Anomaly in bid {bid.id} ({metric}), incident {incident_id}'
            )
        except HTTPError as err:
            logger.warning(f'Failed to create incident for bid {bid.id}: {err}')

    def _sample_service_time(self) -> float:
        """ПЗ1: выборка времени обслуживания ~ Exp(1 / mean_service_time)"""
        return random.expovariate(1.0 / self._mean_service_time)

    async def _report_idle(self, task_id: int, t_service: float) -> None:
        payload = WorkerStatusUpdate(
            worker_id=self._id,
            task_id=task_id,
            status=WorkerStatus.IDLE,
            t_service=t_service,
        ).model_dump(mode='json')

        try:
            async with AsyncClient(timeout=self._REQUEST_TIMEOUT) as client:
                response = await client.post(
                    self._dispatcher_url + self._UPDATE_STATUS_ENDPOINT,
                    json=payload,
                )
                response.raise_for_status()
        except HTTPError as err:
            logger.warning(
                f'Failed to report idle for task {task_id} to dispatcher: {err}'
            )
