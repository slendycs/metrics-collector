import random

from stats.collector import StatsCollector
from stats.models import (
    SearchCandidate,
    SearchRequest,
    SearchResponse,
    SimulationConfig,
    SimulationWorkerConfig,
)
from stats.simulation import Simulation


def search_configs(request: SearchRequest) -> SearchResponse:
    """Перебирает конфигурации и возвращает подходящие под целевые показатели

    Для каждой комбинации (число приборов, размер буфера, среднее время
    обслуживания) запускается отдельная имитация с фиксированным зерном.
    """
    candidates: list[SearchCandidate] = []
    evaluated = 0

    for worker_count in request.worker_counts:
        for capacity in request.buffer_capacities:
            for mean in request.mean_service_times:
                config = SimulationConfig(
                    sources=request.sources,
                    workers=[
                        SimulationWorkerConfig(
                            worker_id=index + 1,
                            priority=index + 1,
                            mean_service_time=mean,
                        )
                        for index in range(worker_count)
                    ],
                    buffer_capacity=capacity,
                )
                random.seed(request.seed)
                simulation = Simulation(config, StatsCollector())
                simulation.run(max_bids=request.max_bids)
                summary = simulation._collector.summary()  # noqa: SLF001
                evaluated += 1

                k_min = min(
                    (w.utilization for w in summary.workers), default=0.0
                )
                t_values = [s.t_total for s in summary.sources]
                candidate = SearchCandidate(
                    worker_count=worker_count,
                    buffer_capacity=capacity,
                    mean_service_time=mean,
                    p_reject=summary.p_reject,
                    k_min=k_min,
                    t_total_max=max(t_values, default=0.0),
                    t_total_avg=(
                        sum(t_values) / len(t_values) if t_values else 0.0
                    ),
                    meets_targets=(
                        summary.p_reject <= request.target_p_reject
                        and k_min >= request.target_utilization
                    ),
                )
                candidates.append(candidate)

    candidates.sort(
        key=lambda c: (
            0 if c.meets_targets else 1,
            c.t_total_max,
            0 if c.k_min >= request.target_utilization else 1,
            c.p_reject,
        )
    )
    best = next((c for c in candidates if c.meets_targets), None)
    return SearchResponse(
        evaluated=evaluated,
        candidates=candidates[:50],
        best=best,
    )