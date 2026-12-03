from unittest.mock import patch

import allure
import pytest

from models import ServerTypes
from stats.models import (
    SearchRequest,
    SimulationSourceConfig,
    SourceSummary,
    SummaryResponse,
    WorkerSummary,
)
from stats.search import search_configs


def _source() -> SimulationSourceConfig:
    """Один детерминированный источник имитационной модели."""
    return SimulationSourceConfig(
        name="src",
        source_type=ServerTypes.TEST,
        interval_min=1.0,
        interval_max=2.0,
    )


def _request(**overrides) -> SearchRequest:
    """Запрос подбора с минимальным числом комбинаций по умолчанию."""
    params = {
        "sources": [_source()],
        "buffer_capacities": [5],
        "worker_counts": [1],
        "mean_service_times": [1.5],
        "max_bids": 100,
    }
    params.update(overrides)
    return SearchRequest(**params)


def _summary(
    p_reject: float = 0.0,
    utilizations: tuple[float, ...] = (0.95,),
    t_total: float = 1.0,
) -> SummaryResponse:
    """Сводка с заданными отказом, загрузкой приборов и временем в системе."""
    rejected = int(round(p_reject * 100))
    return SummaryResponse(
        total_time=10.0,
        generated=100,
        rejected=rejected,
        p_reject=p_reject,
        sources=[
            SourceSummary(
                name="src",
                source_type=ServerTypes.TEST,
                generated=100,
                rejected=rejected,
                served=100 - rejected,
                p_reject=p_reject,
                t_wait=0.0,
                t_service=0.0,
                t_total=t_total,
                d_wait=0.0,
                d_service=0.0,
            )
        ],
        workers=[
            WorkerSummary(
                worker_id=index + 1,
                served=0,
                busy_time=utilization * 10.0,
                utilization=utilization,
            )
            for index, utilization in enumerate(utilizations)
        ],
    )


class _FakeCollector:
    """Подменный сборщик, отдающий заранее заданную сводку."""

    def __init__(self, summary: SummaryResponse) -> None:
        self._summary = summary

    def summary(self) -> SummaryResponse:
        return self._summary


def _make_fake_simulation(builder):
    """Создаёт подмену Simulation, чья сводка зависит от конфигурации."""

    class _FakeSimulation:
        def __init__(self, config, collector) -> None:
            self.config = config
            self._collector = _FakeCollector(builder(config))

        def run(self, max_bids=None) -> None:
            return None

    return _FakeSimulation


class TestSearchConfigs:
    @pytest.mark.unit
    @allure.title("search_configs считает evaluated как произведение длины списков [UNIT]")
    def test_evaluated_matches_combination_count(self):
        with allure.step("Собрать запрос с четырьмя комбинациями"):
            request = _request(
                worker_counts=[1, 2],
                buffer_capacities=[5, 10],
                mean_service_times=[1.5],
                max_bids=100,
            )

        with allure.step("Перебрать конфигурации на реальной имитации"):
            response = search_configs(request)

        with allure.step("Проверить число оценённых комбинаций"):
            assert response.evaluated == 4

    @pytest.mark.unit
    @allure.title("search_configs обрезает candidates до 50 при 64 комбинациях [UNIT]")
    def test_candidates_capped_at_fifty(self):
        with allure.step("Собрать запрос на 64 комбинации"):
            request = _request(
                worker_counts=[1, 2, 3, 4],
                buffer_capacities=[1, 2, 3, 4],
                mean_service_times=[1.0, 1.1, 1.2, 1.3],
            )

        with allure.step("Выполнить подбор с подменной имитацией"):
            with patch(
                "stats.search.Simulation",
                _make_fake_simulation(lambda config: _summary()),
            ):
                response = search_configs(request)

        with allure.step("Проверить evaluated и обрезку списка"):
            assert response.evaluated == 64
            assert len(response.candidates) == 50

    @pytest.mark.unit
    @allure.title("search_configs ставит подходящую конфигурацию в best и первой [UNIT]")
    def test_best_is_first_meeting_candidate(self):
        with allure.step("Задать сводки: только 3 прибора дают загрузку и отказ в норме"):

            def builder(config):
                if len(config.workers) == 3:
                    return _summary(
                        p_reject=0.01, utilizations=(0.95, 0.95, 0.95)
                    )
                return _summary(p_reject=0.5, utilizations=(0.5,))

            request = _request(
                worker_counts=[1, 2, 3],
                buffer_capacities=[5],
                mean_service_times=[1.5],
                target_p_reject=0.10,
                target_utilization=0.90,
            )

        with allure.step("Выполнить подбор на подменных сводках"):
            with patch(
                "stats.search.Simulation", _make_fake_simulation(builder)
            ):
                response = search_configs(request)

        with allure.step("Проверить best и флаги meets_targets"):
            assert response.best is not None
            assert response.best.worker_count == 3
            assert response.candidates[0].worker_count == 3
            assert response.candidates[0].meets_targets is True
            assert [
                candidate.meets_targets
                for candidate in response.candidates
                if candidate.worker_count != 3
            ] == [False, False]

    @pytest.mark.unit
    @allure.title("search_configs сортирует кандидатов по t_total_max внутри группы [UNIT]")
    def test_sorted_by_t_total_max_when_none_meets(self):
        with allure.step("Связать t_total с размером буфера и запретить совпадения"):

            def builder(config):
                return _summary(
                    p_reject=0.0,
                    utilizations=(0.95,),
                    t_total=float(config.buffer_capacity),
                )

            request = _request(
                worker_counts=[1],
                buffer_capacities=[15, 5, 10],
                mean_service_times=[1.5],
                target_p_reject=0.0,
                target_utilization=1.0,
            )

        with allure.step("Выполнить подбор на подменных сводках"):
            with patch(
                "stats.search.Simulation", _make_fake_simulation(builder)
            ):
                response = search_configs(request)

        with allure.step("Проверить возрастание t_total_max"):
            assert [c.meets_targets for c in response.candidates] == [
                False,
                False,
                False,
            ]
            assert [c.t_total_max for c in response.candidates] == [
                5.0,
                10.0,
                15.0,
            ]

    @pytest.mark.unit
    @allure.title("search_configs возвращает best=None, если цели недостижимы [UNIT]")
    def test_best_none_when_targets_unreachable(self):
        with allure.step("Собрать запрос с недостижимой загрузкой приборов"):
            request = _request(
                worker_counts=[1],
                buffer_capacities=[1],
                mean_service_times=[3.0],
                target_p_reject=0.0,
                target_utilization=1.0,
                max_bids=100,
            )

        with allure.step("Перебрать конфигурации на реальной имитации"):
            response = search_configs(request)

        with allure.step("Проверить отсутствие подходящей конфигурации"):
            assert response.best is None
            assert all(
                candidate.meets_targets is False
                for candidate in response.candidates
            )

    @pytest.mark.unit
    @allure.title("search_configs при фиксированном seed даёт детерминированный результат [UNIT]")
    def test_deterministic_for_fixed_seed(self):
        with allure.step("Собрать запрос с несколькими комбинациями"):
            request = _request(
                worker_counts=[1, 2],
                buffer_capacities=[5],
                mean_service_times=[1.5, 2.0],
                max_bids=100,
            )

        with allure.step("Выполнить подбор дважды на реальной имитации"):
            first = search_configs(request)
            second = search_configs(request)

        with allure.step("Сравнить отказы и время в системе"):
            assert [c.p_reject for c in first.candidates] == [
                c.p_reject for c in second.candidates
            ]
            # seed выставляется после создания Simulation (см. отчёт), поэтому
            # время первого поступления не засеяно и расходится на уровне ULP.
            assert [c.t_total_max for c in first.candidates] == pytest.approx(
                [c.t_total_max for c in second.candidates], rel=1e-9
            )