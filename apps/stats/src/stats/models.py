from datetime import datetime
from enum import StrEnum
from typing import Optional

from pydantic import BaseModel, Field, model_validator

from models import ServerTypes, WorkerBidDTO


class EventKind(StrEnum):
    """Тип события в календаре событий (ОД1/ОД3)"""

    GENERATED = 'generated'          # источник сгенерировал заявку (отправка на ДП)
    STORED = 'stored'                # заявка принята и поставлена в буфер
    BUFFER_REJECT = 'buffer_reject'  # отказ в буфере (Д1ОО5)
    TECH_REJECT = 'tech_reject'      # техническая потеря при requeue
    PULLED = 'pulled'                # заявка выбрана из буфера (Д2Б4)
    TAKEN = 'taken'                  # заявка отправлена на прибор (Д2П1)
    DONE = 'done'                    # прибор завершил обслуживание


class TimelineEvent(BaseModel):
    """Событие календаря событий для пошагового режима и диаграмм ОД3"""

    at: float
    kind: EventKind
    source_name: str
    source_type: ServerTypes
    bid_id: int
    seq: Optional[int] = None
    slot: Optional[int] = None
    worker_id: Optional[int] = None
    value: Optional[float] = None  # T_ож для taken, T_обсл для done


class SourceSummary(BaseModel):
    """Строка таблицы 1 (характеристики источников)"""

    name: str
    source_type: ServerTypes
    generated: int
    rejected: int
    served: int
    p_reject: float
    t_wait: float
    t_service: float
    t_total: float
    d_wait: float
    d_service: float


class WorkerSummary(BaseModel):
    """Строка таблицы 2 (характеристики приборов)"""

    worker_id: int
    served: int
    busy_time: float
    utilization: float


class SummaryResponse(BaseModel):
    """Сводная таблица результатов ОР1"""

    total_time: float
    generated: int
    rejected: int
    p_reject: float
    sources: list[SourceSummary]
    workers: list[WorkerSummary]


class PrecisionResponse(BaseModel):
    """Результат оценки необходимого числа реализаций"""

    n_current: int
    p_current: float
    n_required: Optional[int]
    confidence: float
    delta: float


class RejectPayload(BaseModel):
    """Тело webhook технической потери заявки"""

    bid: WorkerBidDTO


class TaskStatusPayload(BaseModel):
    """Тело события постановки заявки на прибор или завершения обслуживания"""

    bid: WorkerBidDTO
    status: str
    worker_id: int = Field(ge=1)
    slot: Optional[int] = None
    duration: float = Field(ge=0.0)
    at: datetime


class SimulationSourceConfig(BaseModel):
    """Источник в имитационной модели (ИБ, ИЗ2)"""

    name: str
    source_type: ServerTypes = ServerTypes.TEST
    interval_min: float = Field(gt=0.0)
    interval_max: float = Field(gt=0.0)

    @model_validator(mode='after')
    def check_interval(self):
        if self.interval_min > self.interval_max:
            raise ValueError('interval_min must be <= interval_max')
        return self


class SimulationWorkerConfig(BaseModel):
    """Прибор в имитационной модели (ПЗ1, Д2П1)"""

    worker_id: int = Field(ge=1)
    priority: int = Field(ge=1)
    mean_service_time: float = Field(gt=0.0)


class SimulationConfig(BaseModel):
    """Параметры имитационной модели, задаваемые вручную"""

    sources: list[SimulationSourceConfig] = Field(min_length=1)
    workers: list[SimulationWorkerConfig] = Field(min_length=1)
    buffer_capacity: int = Field(ge=1)


class SimulationRunRequest(BaseModel):
    """Запрос автоматического прогона модели"""

    max_bids: Optional[int] = Field(default=None, gt=0)
    max_time: Optional[float] = Field(default=None, gt=0.0)
    until_precision: bool = False
    max_iterations: int = Field(default=20, ge=1, le=100)


class WorkerState(BaseModel):
    """Состояние прибора в пошаговом режиме"""

    worker_id: int
    priority: int
    busy: bool
    current_bid_id: Optional[int] = None
    source_name: Optional[str] = None
    source_type: Optional[ServerTypes] = None
    time_in: Optional[float] = None


class BufferSlotState(BaseModel):
    """Состояние одного слота буфера для визуализации"""

    slot: int
    bid_id: Optional[int] = None
    source_name: Optional[str] = None
    source_type: Optional[ServerTypes] = None
    time_in: Optional[float] = None


class SimulationState(BaseModel):
    """Снимок состояния системы для пошагового режима"""

    configured: bool
    finished: bool
    now: float
    generated: int
    rejected: int
    p_reject: float
    buffer_capacity: int
    buffer: list[int]
    buffer_slots: list[BufferSlotState] = []
    workers: list[WorkerState]
    source_generated: dict[str, int]
    source_rejected: dict[str, int]
    last_event: Optional[TimelineEvent] = None


class SimulationStepResponse(BaseModel):
    """Результат одного шага модели"""

    event: Optional[TimelineEvent]
    state: SimulationState


class SimulationStepsRequest(BaseModel):
    """Запрос нескольких шагов модели"""

    count: int = Field(ge=1, le=100000)


class SimulationStepsResponse(BaseModel):
    """Результат нескольких шагов модели"""

    events: list[TimelineEvent]
    state: SimulationState


class SimulationIteration(BaseModel):
    """Итерация подбора числа реализаций"""

    n: int
    p: float
    n_next: Optional[int]


class LiveWorkerState(BaseModel):
    """Состояние воркера в реальном прогоне (диагностика ДВ)"""

    worker_id: int
    url: str = ''
    priority: int = 1
    status: str
    current_bid_id: Optional[int] = None
    started_at: Optional[str] = None


class LiveWorkersResponse(BaseModel):
    """Ответ диагностики воркеров из ДВ"""

    available: bool
    workers: list[LiveWorkerState] = []
    error: Optional[str] = None


class LiveStateResponse(BaseModel):
    """Снимок реального прогона для визуализации"""

    summary: SummaryResponse
    workers: LiveWorkersResponse
    buffer_capacity: int
    in_system: int
    precision: PrecisionResponse


class SearchRequest(BaseModel):
    """Подбор конфигурации под целевые показатели"""

    sources: list[SimulationSourceConfig] = Field(min_length=1)
    buffer_capacities: list[int] = Field(default=[5, 10, 15, 20], min_length=1)
    worker_counts: list[int] = Field(default=[1, 2, 3, 4], min_length=1)
    mean_service_times: list[float] = Field(default=[1.5, 1.8, 2.0], min_length=1)
    target_p_reject: float = Field(default=0.10, ge=0.0, le=1.0)
    target_utilization: float = Field(default=0.90, ge=0.0, le=1.0)
    max_bids: int = Field(default=3000, ge=100, le=100000)
    seed: int = 2026


class SearchCandidate(BaseModel):
    """Вариант конфигурации, проверенный имитационной моделью"""

    worker_count: int
    buffer_capacity: int
    mean_service_time: float
    p_reject: float
    k_min: float
    t_total_max: float
    t_total_avg: float
    meets_targets: bool


class SearchResponse(BaseModel):
    """Результаты автоподбора конфигурации"""

    evaluated: int
    candidates: list[SearchCandidate]
    best: Optional[SearchCandidate] = None


class SimulationRunResponse(BaseModel):
    """Результат автоматического прогона"""

    summary: SummaryResponse
    iterations: list[SimulationIteration] = []
