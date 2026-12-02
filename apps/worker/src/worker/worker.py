import asyncio
import random
from time import monotonic
from typing import Optional

from httpx import AsyncClient, HTTPError

from models import Bid, Metrics, WorkerRegistration, WorkerStatus, WorkerStatusUpdate

from worker.clients.alerts import AlertClient
from worker.clients.timeseries import TimeSeriesDbClient
from worker.config.logger import logger


class Worker:
    """Воркер-прибор: принимает заявку, эмулирует обслуживание и освобождается"""

    _REGISTER_ENDPOINT: str = '/register'
    _UPDATE_STATUS_ENDPOINT: str = '/update-status'
    _REQUEST_TIMEOUT: float = 5.0

    def __init__(
        self,
        worker_id: int,
        priority: int,
        mean_service_time: float,
        anomaly_prob: float,
        dispatcher_url: str,
        worker_url: str,
        db_client: TimeSeriesDbClient,
        alerts_client: AlertClient,
    ) -> None:
        self._id = worker_id
        self._priority = priority
        self._mean_service_time = mean_service_time
        self._anomaly_prob = anomaly_prob
        self._dispatcher_url = dispatcher_url.rstrip('/')
        self._worker_url = worker_url
        self._db = db_client
        self._alerts = alerts_client
        self._busy = False
        self._task: Optional[asyncio.Task] = None

    @property
    def busy(self) -> bool:
        """Занят ли воркер обработкой заявки"""
        return self._busy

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
        logger.info(f'Worker {self._id} registered with priority {self._priority}')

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
        started = monotonic()
        t_service = 0.0
        try:
            t_service = await self._emulate_service()

            try:
                await self._db.write(bid)
            except HTTPError as err:
                logger.warning(f'Failed to write bid {bid.id} to time series DB: {err}')

            if self._is_anomaly(bid.stats):
                metric = self._anomaly_metric(bid.stats)
                try:
                    incident_id = await self._alerts.create_incident(bid, metric)
                    logger.warning(
                        f'Anomaly in bid {bid.id} ({metric}), incident {incident_id}'
                    )
                except HTTPError as err:
                    logger.warning(f'Failed to create incident for bid {bid.id}: {err}')
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - воркер не должен падать
            logger.error(f'Failed to process bid {bid.id}: {err}')
        finally:
            self._busy = False
            duration = t_service or max(0.0, monotonic() - started)
            if bid.id is not None:
                await self._report_idle(bid.id, duration)

    async def _emulate_service(self) -> float:
        """ПЗ1: время обслуживания ~ Exp(1 / mean_service_time)"""
        delay = random.expovariate(1.0 / self._mean_service_time)
        started = monotonic()
        await asyncio.sleep(delay)
        return max(0.0, monotonic() - started)

    def _is_anomaly(self, metrics: Metrics) -> bool:
        """Случайная аномалия с вероятностью `anomaly_prob`"""
        return random.random() < self._anomaly_prob

    @staticmethod
    def _anomaly_metric(metrics: Metrics) -> str:
        return max(
            (('cpu_load', metrics.cpu_load), ('ram_load', metrics.ram_load)),
            key=lambda item: item[1],
        )[0]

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
