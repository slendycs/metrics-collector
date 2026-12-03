from dataclasses import dataclass, field
from typing import Optional

from models import ServerTypes

from stats.events import EventLog
from stats.models import (
    EventKind,
    PrecisionResponse,
    SourceSummary,
    SummaryResponse,
    TimelineEvent,
    WorkerSummary,
)
from stats.precision import PrecisionChecker
from stats.running_stat import RunningStat


@dataclass
class SourceStats:
    """Накопительная статистика одного источника"""

    name: str
    source_type: ServerTypes
    generated: int = 0
    rejected: int = 0
    served: int = 0
    wait: RunningStat = field(default_factory=RunningStat)
    service: RunningStat = field(default_factory=RunningStat)

    @property
    def p_reject(self) -> float:
        return self.rejected / self.generated if self.generated else 0.0

    @property
    def t_total(self) -> float:
        return self.wait.mean + self.service.mean


@dataclass
class WorkerStats:
    """Накопительная статистика одного прибора"""

    worker_id: int
    busy_time: float = 0.0
    served: int = 0


class StatsCollector:
    """Сбор и агрегация статистики СМО (ОР1, ОД1/ОД3)"""

    def __init__(
        self,
        confidence: float = 1.643,
        delta: float = 0.1,
    ) -> None:
        self._sources: dict[str, SourceStats] = {}
        self._workers: dict[int, WorkerStats] = {}
        self._events = EventLog()
        self._checker = PrecisionChecker(confidence, delta)
        self._started_at: Optional[float] = None
        self._ended_at: Optional[float] = None

    # --- приём событий ---

    def record_intake(
        self,
        bid_id: int,
        seq: Optional[int],
        source_name: str,
        source_type: ServerTypes,
        accepted: bool,
        slot: Optional[int],
        at: float,
    ) -> None:
        """Обрабатывает событие постановки в буфер (Д1ОЗ3 / Д1ОО5)"""
        source = self._source(source_name, source_type)
        source.generated += 1
        if not accepted:
            source.rejected += 1

        self._mark(at)
        self._events.append(
            TimelineEvent(
                at=at,
                kind=EventKind.STORED if accepted else EventKind.BUFFER_REJECT,
                source_name=source_name,
                source_type=source_type,
                bid_id=bid_id,
                seq=seq,
                slot=slot,
            )
        )

    def record_event(
        self,
        kind: EventKind,
        bid_id: int,
        source_name: str,
        source_type: ServerTypes,
        at: float,
        seq: Optional[int] = None,
        slot: Optional[int] = None,
        worker_id: Optional[int] = None,
    ) -> None:
        """Добавляет в календарь событие, не меняющее счётчики статистики

        Используется для детализации пути заявки (генерация, выборка из буфера).
        """
        self._mark(at)
        self._events.append(
            TimelineEvent(
                at=at,
                kind=kind,
                source_name=source_name,
                source_type=source_type,
                bid_id=bid_id,
                seq=seq,
                slot=slot,
                worker_id=worker_id,
            )
        )

    def record_generated(
        self,
        bid_id: int,
        source_name: str,
        source_type: ServerTypes,
        at: float,
        seq: Optional[int] = None,
    ) -> None:
        """Источник сгенерировал заявку и отправил её в ДП (ИБ/ИЗ2)"""
        self.record_event(
            EventKind.GENERATED, bid_id, source_name, source_type, at, seq=seq
        )

    def record_pulled(
        self,
        bid_id: int,
        source_name: str,
        source_type: ServerTypes,
        slot: int,
        at: float,
    ) -> None:
        """ДВ выбрал заявку из буфера (Д2Б4)"""
        self.record_event(
            EventKind.PULLED,
            bid_id,
            source_name,
            source_type,
            at,
            slot=slot,
        )

    def record_tech_reject(
        self,
        bid_id: int,
        source_name: str,
        source_type: ServerTypes,
        at: float,
    ) -> None:
        """Обрабатывает техническую потерю заявки при повторной постановке"""
        source = self._source(source_name, source_type)
        source.rejected += 1
        self._mark(at)
        self._events.append(
            TimelineEvent(
                at=at,
                kind=EventKind.TECH_REJECT,
                source_name=source_name,
                source_type=source_type,
                bid_id=bid_id,
            )
        )

    def record_taken(
        self,
        bid_id: int,
        source_name: str,
        source_type: ServerTypes,
        worker_id: int,
        slot: Optional[int],
        wait: float,
        at: float,
    ) -> None:
        """Обрабатывает постановку заявки на прибор (Д2Б4 / Д2П1)"""
        source = self._source(source_name, source_type)
        source.wait.add(wait)
        self._worker(worker_id)
        self._mark(at)
        self._events.append(
            TimelineEvent(
                at=at,
                kind=EventKind.TAKEN,
                source_name=source_name,
                source_type=source_type,
                bid_id=bid_id,
                slot=slot,
                worker_id=worker_id,
                value=wait,
            )
        )

    def record_done(
        self,
        bid_id: int,
        source_name: str,
        source_type: ServerTypes,
        worker_id: int,
        service: float,
        at: float,
    ) -> None:
        """Обрабатывает завершение обслуживания заявки"""
        source = self._source(source_name, source_type)
        source.service.add(service)
        source.served += 1
        worker = self._worker(worker_id)
        worker.busy_time += service
        worker.served += 1
        self._mark(at)
        self._events.append(
            TimelineEvent(
                at=at,
                kind=EventKind.DONE,
                source_name=source_name,
                source_type=source_type,
                bid_id=bid_id,
                worker_id=worker_id,
                value=service,
            )
        )

    # --- отчёты ---

    def summary(self) -> SummaryResponse:
        """Сводная таблица результатов ОР1"""
        total = self.total_time
        sources = [
            SourceSummary(
                name=source.name,
                source_type=source.source_type,
                generated=source.generated,
                rejected=source.rejected,
                served=source.served,
                p_reject=source.p_reject,
                t_wait=source.wait.mean,
                t_service=source.service.mean,
                t_total=source.t_total,
                d_wait=source.wait.variance,
                d_service=source.service.variance,
            )
            for source in self._sources.values()
        ]
        workers = [
            WorkerSummary(
                worker_id=worker.worker_id,
                served=worker.served,
                busy_time=worker.busy_time,
                utilization=worker.busy_time / total if total > 0 else 0.0,
            )
            for worker in self._workers.values()
        ]
        return SummaryResponse(
            total_time=total,
            generated=self.generated,
            rejected=self.rejected,
            p_reject=self.p_reject,
            sources=sources,
            workers=workers,
        )

    def precision(self) -> PrecisionResponse:
        """Оценка необходимого числа реализаций для текущего p"""
        p = self.p_reject
        return PrecisionResponse(
            n_current=self.generated,
            p_current=p,
            n_required=self._checker.required_n(p),
            confidence=self._checker.confidence,
            delta=self._checker.delta,
        )

    def timeline(self) -> list[TimelineEvent]:
        """Календарь событий (ОД3)"""
        return self._events.all()

    @property
    def last_event(self) -> Optional[TimelineEvent]:
        """Последнее зафиксированное событие"""
        return self._events.last()

    def reset(self) -> None:
        """Полностью очищает накопленную статистику"""
        self._sources.clear()
        self._workers.clear()
        self._events.clear()
        self._started_at = None
        self._ended_at = None

    # --- агрегаты ---

    @property
    def generated(self) -> int:
        return sum(source.generated for source in self._sources.values())

    @property
    def rejected(self) -> int:
        return sum(source.rejected for source in self._sources.values())

    @property
    def p_reject(self) -> float:
        return self.rejected / self.generated if self.generated else 0.0

    @property
    def total_time(self) -> float:
        if self._started_at is None or self._ended_at is None:
            return 0.0
        return max(0.0, self._ended_at - self._started_at)

    @property
    def checker(self) -> PrecisionChecker:
        return self._checker

    def generated_by_source(self) -> dict[str, int]:
        return {name: source.generated for name, source in self._sources.items()}

    def rejected_by_source(self) -> dict[str, int]:
        return {name: source.rejected for name, source in self._sources.items()}

    # --- внутреннее ---

    def _source(self, name: str, source_type: ServerTypes) -> SourceStats:
        source = self._sources.get(name)
        if source is None:
            source = SourceStats(name=name, source_type=source_type)
            self._sources[name] = source
        return source

    def _worker(self, worker_id: int) -> WorkerStats:
        worker = self._workers.get(worker_id)
        if worker is None:
            worker = WorkerStats(worker_id=worker_id)
            self._workers[worker_id] = worker
        return worker

    def _mark(self, at: float) -> None:
        if self._started_at is None or at < self._started_at:
            self._started_at = at
        if self._ended_at is None or at > self._ended_at:
            self._ended_at = at
