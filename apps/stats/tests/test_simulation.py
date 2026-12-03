from unittest.mock import patch

import allure
import pytest

from models import ServerTypes
from stats.collector import StatsCollector
from stats.models import (
    EventKind,
    SimulationConfig,
    SimulationSourceConfig,
    SimulationWorkerConfig,
)
from stats.simulation import Simulation, _SimBid


def _make_config(
    capacity: int = 2,
    sources=None,
    workers=None,
) -> SimulationConfig:
    """Собирает конфигурацию модели с заданным буфером, источниками и приборами."""
    sources = sources or [
        SimulationSourceConfig(
            name="src",
            source_type=ServerTypes.TEST,
            interval_min=1.0,
            interval_max=2.0,
        )
    ]
    workers = workers or [
        SimulationWorkerConfig(
            worker_id=1, priority=1, mean_service_time=2.0
        )
    ]
    return SimulationConfig(
        sources=sources, workers=workers, buffer_capacity=capacity
    )


def _make_sim(
    capacity: int = 2,
    sources=None,
    workers=None,
) -> tuple[Simulation, StatsCollector]:
    """Собирает симуляцию с заданным буфером, источниками и приборами."""
    collector = StatsCollector()
    config = _make_config(capacity, sources, workers)
    return Simulation(config, collector), collector


class TestSimulation:
    @pytest.mark.unit
    @allure.title("Симуляция без конфигурации сообщает configured=False [UNIT]")
    def test_state_without_config(self, simulation: Simulation):
        with allure.step("Создать симуляцию без конфигурации и получить состояние"):
            state = simulation.state()

        with allure.step("Проверить пустое состояние"):
            assert simulation.configured is False
            assert state.configured is False
            assert state.buffer_capacity == 0
            assert state.workers == []

    @pytest.mark.unit
    @allure.title("configure пересоздаёт состояние и сбрасывает статистику [UNIT]")
    def test_configure_resets_state(self, simulation: Simulation):
        with allure.step("Настроить модель с одним источником"):
            simulation.configure(
                SimulationConfig(
                    sources=[
                        SimulationSourceConfig(
                            name="src", interval_min=1.0, interval_max=2.0
                        )
                    ],
                    workers=[
                        SimulationWorkerConfig(
                            worker_id=1, priority=1, mean_service_time=2.0
                        )
                    ],
                    buffer_capacity=3,
                )
            )

        with allure.step("Проверить новое состояние"):
            state = simulation.state()
            assert simulation.configured is True
            assert state.configured is True
            assert state.buffer_capacity == 3
            assert state.generated == 0
            assert [worker.worker_id for worker in state.workers] == [1]

    @pytest.mark.unit
    @allure.title("_build планирует первое поступление для каждого источника [UNIT]")
    def test_build_schedules_first_arrivals(self):
        with allure.step("Настроить модель с двумя источниками"):
            simulation, collector = _make_sim(
                sources=[
                    SimulationSourceConfig(
                        name="s1", interval_min=1.0, interval_max=2.0
                    ),
                    SimulationSourceConfig(
                        name="s2", interval_min=3.0, interval_max=4.0
                    ),
                ]
            )

        with allure.step("Проверить запланированные события и пустую статистику"):
            assert len(simulation._heap) == 2
            assert collector.generated == 0

    @pytest.mark.unit
    @allure.title("step на пустой очереди возвращает event=None и finished=True [UNIT]")
    def test_step_on_empty_queue(self, simulation: Simulation):
        with allure.step("Вызвать step без настроенной конфигурации"):
            response = simulation.step()

        with allure.step("Проверить пустой шаг"):
            assert response.event is None
            assert response.state.finished is True

    @pytest.mark.unit
    @allure.title("Д1ОЗ3: _first_free_slot выбирает первое свободное место от начала [UNIT]")
    def test_first_free_slot_from_start(self):
        with allure.step("Настроить модель с буфером 3"):
            simulation, _ = _make_sim(capacity=3)

        with allure.step("Занять слоты 0 и 2"):
            simulation._buffer = {0: None, 2: None}

        with allure.step("Проверить первое свободное место"):
            assert simulation._first_free_slot() == 1

    @pytest.mark.unit
    @allure.title("Д1ОО5: при полном буфере новая заявка отклоняется [UNIT]")
    def test_full_buffer_rejects_new_bid(self):
        with allure.step("Настроить буфер 3 с медленным прибором"):
            simulation, collector = _make_sim(capacity=3)

        with allure.step("Пропустить пять поступлений с медленным обслуживанием"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=100.0
            ):
                responses = [simulation.step() for _ in range(5)]

        with allure.step("Проверить отказ и занятость всех мест"):
            state = responses[-1].state
            assert state.generated == 5
            assert state.rejected == 1
            assert state.buffer == [0, 1, 2]
            assert responses[-1].event.kind is EventKind.BUFFER_REJECT

    @pytest.mark.unit
    @allure.title("Д2Б4: заявка выбирается по приоритету источника и max id [UNIT]")
    def test_pick_bid_priority_and_max_id(self):
        with allure.step("Настроить модель и разложить заявки разных типов"):
            simulation, _ = _make_sim(capacity=3)
            simulation._buffer = {
                0: _SimBid(3, "t", ServerTypes.TEST, 0.0),
                1: _SimBid(2, "s", ServerTypes.STAGING, 0.0),
                2: _SimBid(1, "p", ServerTypes.PRODUCTION, 0.0),
            }

        with allure.step("Проверить выбор production-заявки"):
            assert simulation._pick_bid().source_type is ServerTypes.PRODUCTION

        with allure.step("Сравнить две production-заявки по максимальному id"):
            simulation._buffer = {
                0: _SimBid(1, "p", ServerTypes.PRODUCTION, 0.0),
                1: _SimBid(5, "p", ServerTypes.PRODUCTION, 0.0),
            }
            assert simulation._pick_bid().bid_id == 5

    @pytest.mark.unit
    @allure.title("Д2П1: прибор выбирается по min(priority, worker_id) [UNIT]")
    def test_first_idle_worker_priority_then_id(self):
        with allure.step("Настроить двух приборов с разными приоритетами"):
            simulation, _ = _make_sim(
                capacity=3,
                workers=[
                    SimulationWorkerConfig(
                        worker_id=2, priority=2, mean_service_time=2.0
                    ),
                    SimulationWorkerConfig(
                        worker_id=1, priority=1, mean_service_time=2.0
                    ),
                ],
            )

        with allure.step("Проверить выбор прибора с минимальным приоритетом"):
            assert simulation._first_idle_worker().worker_id == 1

        with allure.step("Занять первый прибор и проверить следующий"):
            simulation._workers[1].busy = True
            assert simulation._first_idle_worker().worker_id == 2

    @pytest.mark.unit
    @allure.title("step обрабатывает одно событие поступления за раз [UNIT]")
    def test_step_processes_single_arrival(self):
        with allure.step("Настроить модель с фиксированными интервалами"):
            collector = StatsCollector()
            simulation = Simulation(config=None, collector=collector)

        with allure.step("Выполнить настройку и один шаг под патчем"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=5.0
            ):
                simulation.configure(_make_config(capacity=2))
                response = simulation.step()

        with allure.step("Проверить одно событие и рост счётчика"):
            assert response.event is not None
            assert response.event.kind is EventKind.TAKEN
            assert collector.generated == 1
            assert response.state.now == pytest.approx(1.0)

    @pytest.mark.unit
    @allure.title("step обрабатывает освобождение прибора и завершает заявку [UNIT]")
    def test_step_processes_completion(self):
        with allure.step("Настроить модель с быстрым обслуживанием"):
            simulation, collector = _make_sim(capacity=2)

        with allure.step("Выполнить шаг поступления и шаг завершения"):
            with patch(
                "stats.simulation.random.uniform", return_value=10.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=1.0
            ):
                simulation.step()
                response = simulation.step()

        with allure.step("Проверить событие DONE и освобождение прибора"):
            assert response.event.kind is EventKind.DONE
            assert response.state.workers[0].busy is False
            assert response.state.workers[0].current_bid_id is None
            assert collector.summary().sources[0].served == 1

    @pytest.mark.unit
    @allure.title("run останавливает генерацию на max_bids и дослуживает очередь [UNIT]")
    def test_run_stops_at_max_bids(self):
        with allure.step("Настроить модель и запустить прогон до 3 заявок"):
            simulation, collector = _make_sim(capacity=5)

        with allure.step("Выполнить run с max_bids=3"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=0.5
            ):
                simulation.run(max_bids=3)

        with allure.step("Проверить число заявок и завершение прогона"):
            state = simulation.state()
            assert state.generated == 3
            assert state.finished is True
            assert all(worker.busy is False for worker in state.workers)

    @pytest.mark.unit
    @allure.title("run_until_precise выполняет итерации при p>0 [UNIT]")
    def test_run_until_precise_with_rejects(self):
        with allure.step("Настроить узкий буфер, дающий отказы"):
            simulation, _ = _make_sim(capacity=1)

        with allure.step("Запустить подбор точности"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=10.0
            ):
                iterations = simulation.run_until_precise(
                    max_iterations=5, start_n=100
                )

        with allure.step("Проверить итерации с ненулевой вероятностью отказа"):
            assert iterations
            assert iterations[0].n == 100
            assert all(iteration.p > 0 for iteration in iterations)
            assert all(
                iteration.n_next is not None for iteration in iterations
            )

    @pytest.mark.unit
    @allure.title("run_until_precise удваивает n, когда отказов нет [UNIT]")
    def test_run_until_precise_without_rejects(self):
        with allure.step("Настроить широкий буфер без отказов"):
            simulation, _ = _make_sim(capacity=5)

        with allure.step("Запустить подбор точности"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=0.001
            ):
                iterations = simulation.run_until_precise(
                    max_iterations=5, start_n=100
                )

        with allure.step("Проверить нулевую вероятность и последовательное удвоение n"):
            assert [iteration.n for iteration in iterations] == [
                100,
                200,
                400,
                800,
                1600,
            ]
            assert all(iteration.p == pytest.approx(0.0) for iteration in iterations)
            assert all(
                iteration.n_next is None for iteration in iterations
            )

    @pytest.mark.unit
    @allure.title("Прогон детерминирован при фиксированных интервалах и обслуживании [UNIT]")
    def test_run_is_deterministic_with_patched_random(self):
        with allure.step("Подготовить два одинаковых прогона"):
            first_sim, first = _make_sim(capacity=3)
            second_sim, second = _make_sim(capacity=3)

        with allure.step("Выполнить оба прогона с одинаковыми патчами"):
            for sim in (first_sim, second_sim):
                with patch(
                    "stats.simulation.random.uniform", return_value=1.0
                ), patch(
                    "stats.simulation.random.expovariate", return_value=0.7
                ):
                    sim.run(max_bids=6)

        with allure.step("Сравнить последовательности событий"):
            assert [event.kind for event in first.timeline()] == [
                event.kind for event in second.timeline()
            ]
            assert first.generated == second.generated
            assert first.rejected == second.rejected
