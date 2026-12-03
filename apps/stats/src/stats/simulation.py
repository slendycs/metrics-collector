import heapq
import random
from dataclasses import dataclass
from typing import Optional

from models import ServerTypes

from stats.collector import StatsCollector
from stats.models import (
    BufferSlotState,
    SimulationConfig,
    SimulationIteration,
    SimulationState,
    SimulationStepResponse,
    TimelineEvent,
    WorkerState,
)


_SOURCE_PRIORITY: dict[ServerTypes, int] = {
    ServerTypes.PRODUCTION: 1,
    ServerTypes.STAGING: 2,
    ServerTypes.TEST: 3,
}


@dataclass
class _SimBid:
    """Заявка внутри имитационной модели"""

    bid_id: int
    source_name: str
    source_type: ServerTypes
    time_in: float
    slot: int = -1


@dataclass
class _SimWorker:
    """Прибор внутри имитационной модели"""

    worker_id: int
    priority: int
    mean_service_time: float
    busy: bool = False
    current: Optional[_SimBid] = None
    service_started: float = 0.0


class Simulation:
    """Дискретно-событийная модель СМО варианта 27

    События: поступление заявки (ИБ, ИЗ2), освобождение прибора (ПЗ1).
    Дисциплины: Д1ОЗ3/Д1ОО5 (буфер), Д2Б4 (выбор заявки), Д2П1 (выбор прибора).
    """

    _ARRIVAL = 'arrival'
    _COMPLETE = 'complete'

    def __init__(
        self,
        config: Optional[SimulationConfig],
        collector: StatsCollector,
    ) -> None:
        self._config = config
        self._collector = collector
        self._heap: list[tuple[float, int, str, int]] = []
        self._order = 0
        self._buffer: dict[int, _SimBid] = {}
        self._workers: list[_SimWorker] = []
        self._now = 0.0
        self._next_bid_id = 1
        self._generated = 0
        self._bid_limit: Optional[int] = None
        self._time_limit: Optional[float] = None
        self._last_event: Optional[TimelineEvent] = None
        self._finished = True
        if config is not None:
            self._build()

    @property
    def configured(self) -> bool:
        return self._config is not None

    @property
    def config(self) -> Optional[SimulationConfig]:
        return self._config

    @property
    def collector(self) -> StatsCollector:
        """Сборщик статистики, принадлежащий только этой модели"""
        return self._collector

    def summary(self):
        """Сводная таблица ОР1 по этой модели"""
        return self._collector.summary()

    def timeline(self):
        """Календарь событий этой модели (ОД3)"""
        return self._collector.timeline()

    def precision(self):
        """Оценка числа реализаций по этой модели"""
        return self._collector.precision()

    def configure(self, config: SimulationConfig) -> None:
        """Задаёт параметры модели вручную и перезапускает её"""
        self._config = config
        self._build()

    def reset(self) -> None:
        """Сбрасывает состояние модели и накопленную статистику"""
        self._build()

    def step(self) -> SimulationStepResponse:
        """Ручной режим: обрабатывает одно особое событие"""
        if not self._heap:
            self._finished = True
            return SimulationStepResponse(event=None, state=self.state())

        time, _, kind, index = heapq.heappop(self._heap)
        self._now = time
        if kind == self._ARRIVAL:
            self._handle_arrival(index)
        else:
            self._handle_complete(index)
        self._mark_finished()
        return SimulationStepResponse(event=self._last_event, state=self.state())

    def run(
        self,
        max_bids: Optional[int] = None,
        max_time: Optional[float] = None,
    ) -> None:
        """Автоматический режим: прогон до лимита, затем дослуживание очереди"""
        self._bid_limit = max_bids
        self._time_limit = max_time
        while self._heap:
            time, _, kind, index = heapq.heappop(self._heap)
            self._now = time
            if kind == self._ARRIVAL:
                self._handle_arrival(index)
            else:
                self._handle_complete(index)
        self._finished = True

    def run_until_precise(
        self,
        max_iterations: int = 20,
        start_n: int = 100,
        max_n: int = 1_000_000,
    ) -> list[SimulationIteration]:
        """Итерационный подбор числа реализаций до заданной точности

        Если отказов нет (p = 0), формула неприменима, поэтому N удваивается,
        пока не появятся отказы или не будет достигнут предел `max_n`.
        """
        iterations: list[SimulationIteration] = []
        n = start_n
        previous: Optional[float] = None

        for _ in range(max_iterations):
            self._build()
            self.run(max_bids=n)
            p = self._collector.p_reject
            n_next = self._collector.checker.required_n(p)
            iterations.append(
                SimulationIteration(n=n, p=p, n_next=n_next)
            )

            if previous is not None and previous > 0.0 and self._collector.checker.is_precise(previous, p):
                break

            previous = p
            if n_next is None:
                if n >= max_n:
                    break
                n = min(n * 2, max_n)
            else:
                n = n_next

        return iterations

    def state(self) -> SimulationState:
        """Снимок состояния системы для пошагового режима"""
        total = self._collector.generated
        rejected = self._collector.rejected
        capacity = self._config.buffer_capacity if self._config else 0

        buffer_slots = []
        for slot in range(capacity):
            bid = self._buffer.get(slot)
            buffer_slots.append(
                BufferSlotState(
                    slot=slot,
                    bid_id=bid.bid_id if bid else None,
                    source_name=bid.source_name if bid else None,
                    source_type=bid.source_type if bid else None,
                    time_in=bid.time_in if bid else None,
                )
            )

        return SimulationState(
            configured=self.configured,
            finished=self._finished,
            now=self._now,
            generated=total,
            rejected=rejected,
            p_reject=rejected / total if total else 0.0,
            buffer_capacity=capacity,
            buffer=sorted(self._buffer.keys()),
            buffer_slots=buffer_slots,
            workers=[
                WorkerState(
                    worker_id=worker.worker_id,
                    priority=worker.priority,
                    busy=worker.busy,
                    current_bid_id=(
                        worker.current.bid_id if worker.current else None
                    ),
                    source_name=(
                        worker.current.source_name if worker.current else None
                    ),
                    source_type=(
                        worker.current.source_type if worker.current else None
                    ),
                    time_in=(
                        worker.current.time_in if worker.current else None
                    ),
                )
                for worker in self._workers
            ],
            source_generated=self._collector.generated_by_source(),
            source_rejected=self._collector.rejected_by_source(),
            last_event=self._last_event,
        )

    # --- внутреннее ---

    def _build(self) -> None:
        self._collector.reset()
        self._heap = []
        self._order = 0
        self._buffer = {}
        self._now = 0.0
        self._next_bid_id = 1
        self._generated = 0
        self._bid_limit = None
        self._time_limit = None
        self._last_event = None
        self._workers = []
        self._finished = self._config is None

        if self._config is None:
            return

        self._workers = [
            _SimWorker(
                worker_id=worker.worker_id,
                priority=worker.priority,
                mean_service_time=worker.mean_service_time,
            )
            for worker in self._config.workers
        ]
        for index, source in enumerate(self._config.sources):
            self._push(
                random.uniform(source.interval_min, source.interval_max),
                self._ARRIVAL,
                index,
            )

    def _push(self, at: float, kind: str, index: int) -> None:
        self._order += 1
        heapq.heappush(self._heap, (at, self._order, kind, index))

    def _handle_arrival(self, index: int) -> None:
        source = self._config.sources[index]  # type: ignore[union-attr]
        self._generated += 1
        bid = _SimBid(
            bid_id=self._next_bid_id,
            source_name=source.name,
            source_type=source.source_type,
            time_in=self._now,
        )
        self._next_bid_id += 1

        self._collector.record_generated(
            bid_id=bid.bid_id,
            source_name=source.name,
            source_type=source.source_type,
            at=self._now,
        )

        if len(self._buffer) >= self._config.buffer_capacity:  # type: ignore[union-attr]
            self._collector.record_intake(
                bid_id=bid.bid_id,
                seq=None,
                source_name=source.name,
                source_type=source.source_type,
                accepted=False,
                slot=None,
                at=self._now,
            )
        else:
            slot = self._first_free_slot()
            bid.slot = slot
            self._buffer[slot] = bid
            self._collector.record_intake(
                bid_id=bid.bid_id,
                seq=None,
                source_name=source.name,
                source_type=source.source_type,
                accepted=True,
                slot=slot,
                at=self._now,
            )
            self._dispatch()

        self._last_event = self._collector.last_event
        self._schedule_next(index)

    def _handle_complete(self, worker_id: int) -> None:
        worker = next(
            item for item in self._workers if item.worker_id == worker_id
        )
        bid = worker.current
        if bid is not None:
            self._collector.record_done(
                bid_id=bid.bid_id,
                source_name=bid.source_name,
                source_type=bid.source_type,
                worker_id=worker.worker_id,
                service=max(0.0, self._now - worker.service_started),
                at=self._now,
            )
        worker.busy = False
        worker.current = None
        self._last_event = self._collector.last_event
        self._dispatch()

    def _dispatch(self) -> None:
        while self._buffer:
            worker = self._first_idle_worker()
            if worker is None:
                return
            bid = self._pick_bid()
            del self._buffer[bid.slot]
            worker.busy = True
            worker.current = bid
            worker.service_started = self._now
            self._collector.record_pulled(
                bid_id=bid.bid_id,
                source_name=bid.source_name,
                source_type=bid.source_type,
                slot=bid.slot,
                at=self._now,
            )
            self._collector.record_taken(
                bid_id=bid.bid_id,
                source_name=bid.source_name,
                source_type=bid.source_type,
                worker_id=worker.worker_id,
                slot=bid.slot,
                wait=max(0.0, self._now - bid.time_in),
                at=self._now,
            )
            duration = random.expovariate(1.0 / worker.mean_service_time)
            self._push(self._now + duration, self._COMPLETE, worker.worker_id)

    def _pick_bid(self) -> _SimBid:
        """Д2Б4: приоритет источника, при равных — последняя по id"""
        return min(
            self._buffer.values(),
            key=lambda bid: (_SOURCE_PRIORITY[bid.source_type], -bid.bid_id),
        )

    def _first_free_slot(self) -> int:
        """Д1ОЗ3: первое свободное место от начала"""
        capacity = self._config.buffer_capacity if self._config else 0
        for slot in range(capacity):
            if slot not in self._buffer:
                return slot
        return capacity - 1

    def _first_idle_worker(self) -> Optional[_SimWorker]:
        """Д2П1: первый свободный прибор по возрастанию priority, затем id"""
        idle = (worker for worker in self._workers if not worker.busy)
        return min(idle, key=lambda worker: (worker.priority, worker.worker_id), default=None)

    def _schedule_next(self, index: int) -> None:
        if self._bid_limit is not None and self._generated >= self._bid_limit:
            return
        if self._time_limit is not None and self._now >= self._time_limit:
            return
        source = self._config.sources[index]  # type: ignore[union-attr]
        delay = random.uniform(source.interval_min, source.interval_max)
        self._push(self._now + delay, self._ARRIVAL, index)

    def _mark_finished(self) -> None:
        self._finished = not self._heap
