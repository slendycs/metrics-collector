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
    @allure.title("Поступление пишет generated -> stored -> pulled -> taken [UNIT]")
    def test_arrival_event_order(self):
        with allure.step("Настроить модель со свободным прибором"):
            simulation, collector = _make_sim(capacity=2)

        with allure.step("Выполнить одно поступление под фиксированными задержками"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=5.0
            ):
                simulation.step()

        with allure.step("Проверить порядок событий пути заявки"):
            kinds = [event.kind for event in collector.timeline()]
            assert kinds == [
                EventKind.GENERATED,
                EventKind.STORED,
                EventKind.PULLED,
                EventKind.TAKEN,
            ]
            first_at = collector.timeline()[0].at
            assert all(
                event.at == pytest.approx(first_at)
                for event in collector.timeline()
            )

    @pytest.mark.unit
    @allure.title("generate-событие не увеличивает счётчик generated в summary [UNIT]")
    def test_generated_event_not_counted_in_summary(self):
        with allure.step("Настроить модель и выполнить одно поступление"):
            simulation, collector = _make_sim(capacity=2)
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=5.0
            ):
                simulation.step()

        with allure.step("Проверить, что событие GENERATED одно, а счётчик равен 1"):
            generated_events = [
                event
                for event in collector.timeline()
                if event.kind is EventKind.GENERATED
            ]
            assert len(generated_events) == 1
            assert collector.summary().generated == 1

    @pytest.mark.unit
    @allure.title("При отказе буфера пишутся generated -> buffer_reject без pulled/taken [UNIT]")
    def test_buffer_reject_event_order(self):
        with allure.step("Настроить узкий буфер и медленный прибор"):
            simulation, collector = _make_sim(capacity=1)

        with allure.step("Заполнить прибор и буфер двумя поступлениями"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=100.0
            ):
                simulation.step()
                simulation.step()
                before = len(collector.timeline())

        with allure.step("Выполнить третье поступление при полном буфере"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=100.0
            ):
                simulation.step()

        with allure.step("Проверить только события отказа"):
            new_events = collector.timeline()[before:]
            assert [event.kind for event in new_events] == [
                EventKind.GENERATED,
                EventKind.BUFFER_REJECT,
            ]

    @pytest.mark.unit
    @allure.title("Завершение обслуживания пишет событие done [UNIT]")
    def test_completion_appends_done_event(self):
        with allure.step("Настроить модель с быстрым обслуживанием"):
            simulation, collector = _make_sim(capacity=2)

        with allure.step("Выполнить поступление и завершение"):
            with patch(
                "stats.simulation.random.uniform", return_value=10.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=1.0
            ):
                simulation.step()
                simulation.step()

        with allure.step("Проверить последнее событие DONE"):
            last_event = collector.timeline()[-1]
            assert last_event.kind is EventKind.DONE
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

    @pytest.mark.unit
    @allure.title("state без конфигурации отдаёт пустые слоты и last_event=None [UNIT]")
    def test_state_without_config_empty_slots(self, simulation: Simulation):
        with allure.step("Получить состояние симуляции без конфигурации"):
            state = simulation.state()

        with allure.step("Проверить пустые слоты и отсутствие события"):
            assert state.buffer_slots == []
            assert state.last_event is None

    @pytest.mark.unit
    @allure.title("state описывает все слоты буфера 0..capacity-1 [UNIT]")
    def test_state_buffer_slots_cover_capacity(self):
        with allure.step("Настроить модель с буфером 3"):
            simulation, _ = _make_sim(capacity=3)

        with allure.step("Проверить список слотов"):
            state = simulation.state()
            assert [slot.slot for slot in state.buffer_slots] == [0, 1, 2]
            assert all(slot.bid_id is None for slot in state.buffer_slots)

    @pytest.mark.unit
    @allure.title("Занятый слот буфера содержит id и источник заявки [UNIT]")
    def test_state_occupied_slot_has_bid_and_source(self):
        with allure.step("Настроить модель и поставить заявку в буфер"):
            collector = StatsCollector()
            simulation = Simulation(config=None, collector=collector)
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=100.0
            ):
                simulation.configure(_make_config(capacity=3))
                simulation.step()
                response = simulation.step()

        with allure.step("Проверить содержимое занятого слота 0"):
            slot = response.state.buffer_slots[0]
            assert slot.bid_id == 2
            assert slot.source_name == "src"
            assert slot.source_type is ServerTypes.TEST
            assert slot.time_in == pytest.approx(2.0)
            assert response.state.buffer == [0]

    @pytest.mark.unit
    @allure.title("state прибора отражает текущую заявку при занятости [UNIT]")
    def test_state_worker_reflects_current_bid(self):
        with allure.step("Настроить модель и выполнить одно поступление"):
            collector = StatsCollector()
            simulation = Simulation(config=None, collector=collector)
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=5.0
            ):
                simulation.configure(_make_config(capacity=2))
                response = simulation.step()

        with allure.step("Проверить текущую заявку прибора"):
            worker = response.state.workers[0]
            assert worker.busy is True
            assert worker.current_bid_id == 1
            assert worker.source_name == "src"
            assert worker.source_type is ServerTypes.TEST
            assert worker.time_in == pytest.approx(1.0)

    @pytest.mark.unit
    @allure.title("state.last_event пуст после configure и заполнен после шага [UNIT]")
    def test_state_last_event_tracks_steps(self):
        with allure.step("Настроить модель и проверить пустое последнее событие"):
            simulation, _ = _make_sim(capacity=2)
            assert simulation.state().last_event is None

        with allure.step("Выполнить шаг и проверить последнее событие"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=5.0
            ):
                response = simulation.step()
            last_event = response.state.last_event
            assert last_event is not None
            assert last_event.kind is EventKind.TAKEN
            assert last_event.bid_id == 1

    @pytest.mark.unit
    @allure.title("state.buffer согласован со списком занятых слотов [UNIT]")
    def test_state_buffer_matches_slots(self):
        with allure.step("Настроить модель и заполнить буфер"):
            simulation, _ = _make_sim(capacity=3)
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=100.0
            ):
                for _ in range(3):
                    response = simulation.step()

        with allure.step("Сравнить buffer с занятыми слотами"):
            state = response.state
            occupied = [
                slot.slot
                for slot in state.buffer_slots
                if slot.bid_id is not None
            ]
            assert state.buffer == occupied

    @pytest.mark.unit
    @allure.title("collector возвращает внедрённый сборщик статистики [UNIT]")
    def test_collector_property_returns_injected(
        self, simulation: Simulation, collector: StatsCollector
    ):
        with allure.step("Сравнить свойство collector с внедрённым сборщиком"):
            assert simulation.collector is collector

    @pytest.mark.unit
    @allure.title(
        "summary, timeline и precision делегируют своему сборщику [UNIT]"
    )
    def test_reports_delegate_to_own_collector(
        self, simulation: Simulation, collector: StatsCollector
    ):
        with allure.step("Записать в сборщик принятую и отклонённую заявки"):
            collector.record_intake(
                1, 1, "agent-1", ServerTypes.TEST, True, 0, at=0.0
            )
            collector.record_intake(
                2, 2, "agent-1", ServerTypes.TEST, False, None, at=1.0
            )

        with allure.step("Получить отчёты через методы модели"):
            summary = simulation.summary()
            timeline = simulation.timeline()
            precision = simulation.precision()

        with allure.step("Проверить делегирование сборщику модели"):
            assert summary == collector.summary()
            assert summary.generated == 2
            assert summary.rejected == 1
            assert timeline == collector.timeline()
            assert precision == collector.precision()
            assert precision.n_current == 2

    @pytest.mark.unit
    @allure.title("configure пересоздаёт модель с пустыми timeline и summary [UNIT]")
    def test_configure_resets_to_empty_model(
        self,
        simulation: Simulation,
        collector: StatsCollector,
        simulation_config: SimulationConfig,
    ):
        with allure.step("Накопить статистику в сборщике до настройки"):
            collector.record_intake(
                1, 1, "old", ServerTypes.TEST, True, 0, at=0.0
            )
            assert simulation.timeline()

        with allure.step("Настроить модель"):
            simulation.configure(simulation_config)

        with allure.step("Проверить пустые отчёты новой модели"):
            assert simulation.timeline() == []
            summary = simulation.summary()
            assert summary.generated == 0
            assert summary.sources == []
