import allure
import pytest
from pydantic import ValidationError

from models import ServerTypes
from stats.models import (
    BufferSlotState,
    EventKind,
    LiveStateResponse,
    LiveWorkersResponse,
    LiveWorkerState,
    PrecisionResponse,
    RejectPayload,
    SearchCandidate,
    SearchRequest,
    SearchResponse,
    SimulationConfig,
    SimulationRunRequest,
    SimulationSourceConfig,
    SimulationState,
    SimulationStepsRequest,
    SimulationWorkerConfig,
    SummaryResponse,
    TaskStatusPayload,
)


class TestStatsModels:
    @pytest.mark.unit
    @allure.title("EventKind содержит все типы событий календаря [UNIT]")
    def test_event_kind_values(self):
        with allure.step("Сравнить значения EventKind"):
            assert [kind.value for kind in EventKind] == [
                "generated",
                "stored",
                "buffer_reject",
                "tech_reject",
                "pulled",
                "taken",
                "done",
            ]

    @pytest.mark.unit
    @allure.title("SimulationSourceConfig по умолчанию имеет тип test [UNIT]")
    def test_source_config_default_type(self):
        with allure.step("Создать конфигурацию источника без source_type"):
            config = SimulationSourceConfig(
                name="src", interval_min=1.0, interval_max=2.0
            )

        with allure.step("Проверить тип по умолчанию и интервалы"):
            assert config.source_type is ServerTypes.TEST
            assert config.interval_min == pytest.approx(1.0)
            assert config.interval_max == pytest.approx(2.0)

    @pytest.mark.unit
    @allure.title("SimulationSourceConfig допускает interval_min == interval_max [UNIT]")
    def test_source_config_allows_equal_intervals(self):
        with allure.step("Создать источник с равными границами интервала"):
            config = SimulationSourceConfig(
                name="src", interval_min=2.0, interval_max=2.0
            )

        with allure.step("Проверить границы интервала"):
            assert config.interval_min == pytest.approx(2.0)
            assert config.interval_max == pytest.approx(2.0)

    @pytest.mark.unit
    @allure.title("SimulationSourceConfig отклоняет interval_min > interval_max [UNIT]")
    def test_source_config_rejects_inverted_intervals(self):
        with allure.step("Попытаться создать источник с перевёрнутым интервалом"):
            with pytest.raises(ValidationError):
                SimulationSourceConfig(
                    name="src", interval_min=3.0, interval_max=1.0
                )

    @pytest.mark.unit
    @allure.title("SimulationSourceConfig отклоняет неположительные интервалы [UNIT]")
    @pytest.mark.parametrize(
        ("interval_min", "interval_max"),
        [
            pytest.param(0.0, 1.0, id="min-zero"),
            pytest.param(-1.0, 1.0, id="min-negative"),
            pytest.param(1.0, 0.0, id="max-zero"),
        ],
    )
    def test_source_config_rejects_non_positive_intervals(
        self, interval_min, interval_max
    ):
        with allure.step("Попытаться создать источник с неположительным интервалом"):
            with pytest.raises(ValidationError):
                SimulationSourceConfig(
                    name="src",
                    interval_min=interval_min,
                    interval_max=interval_max,
                )

    @pytest.mark.unit
    @allure.title("SimulationWorkerConfig отклоняет worker_id и priority меньше 1 [UNIT]")
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            pytest.param("worker_id", 0, id="worker-id-zero"),
            pytest.param("priority", 0, id="priority-zero"),
        ],
    )
    def test_worker_config_rejects_small_ids(self, field, value):
        with allure.step(f"Попытаться создать прибор с {field}={value}"):
            kwargs = {
                "worker_id": 1,
                "priority": 1,
                "mean_service_time": 1.0,
            }
            kwargs[field] = value
            with pytest.raises(ValidationError):
                SimulationWorkerConfig(**kwargs)

    @pytest.mark.unit
    @allure.title("SimulationWorkerConfig отклоняет mean_service_time<=0 [UNIT]")
    @pytest.mark.parametrize(
        "mean_service_time",
        [
            pytest.param(0.0, id="zero"),
            pytest.param(-1.0, id="negative"),
        ],
    )
    def test_worker_config_rejects_non_positive_service_time(
        self, mean_service_time
    ):
        with allure.step("Попытаться создать прибор с неположительным временем"):
            with pytest.raises(ValidationError):
                SimulationWorkerConfig(
                    worker_id=1,
                    priority=1,
                    mean_service_time=mean_service_time,
                )

    @pytest.mark.unit
    @allure.title("SimulationConfig отклоняет buffer_capacity<1 [UNIT]")
    def test_simulation_config_rejects_small_buffer(self):
        with allure.step("Попытаться создать конфигурацию с буфером 0"):
            with pytest.raises(ValidationError):
                SimulationConfig(
                    sources=[
                        SimulationSourceConfig(
                            name="src", interval_min=1.0, interval_max=2.0
                        )
                    ],
                    workers=[
                        SimulationWorkerConfig(
                            worker_id=1, priority=1, mean_service_time=1.0
                        )
                    ],
                    buffer_capacity=0,
                )

    @pytest.mark.unit
    @allure.title("SimulationConfig требует хотя бы один источник и прибор [UNIT]")
    @pytest.mark.parametrize(
        ("sources", "workers"),
        [
            pytest.param([], [
                SimulationWorkerConfig(
                    worker_id=1, priority=1, mean_service_time=1.0
                )
            ], id="no-sources"),
            pytest.param([
                SimulationSourceConfig(
                    name="src", interval_min=1.0, interval_max=2.0
                )
            ], [], id="no-workers"),
        ],
    )
    def test_simulation_config_requires_members(self, sources, workers):
        with allure.step("Попытаться создать конфигурацию с пустым списком"):
            with pytest.raises(ValidationError):
                SimulationConfig(
                    sources=sources,
                    workers=workers,
                    buffer_capacity=2,
                )

    @pytest.mark.unit
    @allure.title("TaskStatusPayload отклоняет worker_id<1 и отрицательный duration [UNIT]")
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            pytest.param("worker_id", 0, id="worker-id-zero"),
            pytest.param("duration", -0.5, id="negative-duration"),
        ],
    )
    def test_task_status_payload_validates_numbers(
        self, worker_bid_payload, field, value
    ):
        with allure.step(f"Собрать payload с {field}={value}"):
            payload = {
                "bid": worker_bid_payload,
                "status": "taken",
                "worker_id": 1,
                "slot": 0,
                "duration": 1.0,
                "at": "2026-01-01T12:00:01",
            }
            payload[field] = value

        with allure.step("Провалидировать payload"):
            with pytest.raises(ValidationError):
                TaskStatusPayload.model_validate(payload)

    @pytest.mark.unit
    @allure.title("TaskStatusPayload принимает duration=0 и slot=None [UNIT]")
    def test_task_status_payload_accepts_zero_duration(
        self, worker_bid_payload
    ):
        with allure.step("Собрать минимально валидный payload"):
            payload = {
                "bid": worker_bid_payload,
                "status": "done",
                "worker_id": 1,
                "duration": 0.0,
                "at": "2026-01-01T12:00:01",
            }

        with allure.step("Провалидировать payload"):
            parsed = TaskStatusPayload.model_validate(payload)

        with allure.step("Проверить поля"):
            assert parsed.duration == pytest.approx(0.0)
            assert parsed.slot is None
            assert parsed.worker_id == 1

    @pytest.mark.unit
    @allure.title("SimulationRunRequest имеет дефолты и границы max_iterations [UNIT]")
    def test_run_request_defaults(self):
        with allure.step("Создать запрос прогона без аргументов"):
            request = SimulationRunRequest()

        with allure.step("Проверить значения по умолчанию"):
            assert request.max_bids is None
            assert request.max_time is None
            assert request.until_precision is False
            assert request.max_iterations == 20

    @pytest.mark.unit
    @allure.title("SimulationRunRequest отклоняет max_iterations вне 1..100 [UNIT]")
    @pytest.mark.parametrize(
        "max_iterations",
        [
            pytest.param(0, id="zero"),
            pytest.param(101, id="too-big"),
        ],
    )
    def test_run_request_rejects_bad_iterations(self, max_iterations):
        with allure.step(f"Попытаться создать запрос с max_iterations={max_iterations}"):
            with pytest.raises(ValidationError):
                SimulationRunRequest(max_iterations=max_iterations)

    @pytest.mark.unit
    @allure.title("SimulationRunRequest отклоняет неположительные лимиты [UNIT]")
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            pytest.param("max_bids", 0, id="bids-zero"),
            pytest.param("max_time", 0.0, id="time-zero"),
        ],
    )
    def test_run_request_rejects_non_positive_limits(self, field, value):
        with allure.step(f"Попытаться создать запрос с {field}={value}"):
            with pytest.raises(ValidationError):
                SimulationRunRequest(**{field: value})

    @pytest.mark.unit
    @allure.title("RejectPayload оборачивает WorkerBidDTO [UNIT]")
    def test_reject_payload_wraps_bid(self, worker_bid_payload):
        with allure.step("Провалидировать payload технической потери"):
            payload = RejectPayload.model_validate({"bid": worker_bid_payload})

        with allure.step("Проверить вложенную заявку"):
            assert payload.bid.id == 42
            assert payload.bid.source_name == "agent-1"
            assert payload.bid.source_type is ServerTypes.TEST

    @pytest.mark.unit
    @allure.title("BufferSlotState по умолчанию имеет пустые поля заявки [UNIT]")
    def test_buffer_slot_state_defaults(self):
        with allure.step("Создать состояние слота только с номером"):
            slot = BufferSlotState(slot=2)

        with allure.step("Проверить значения по умолчанию"):
            assert slot.slot == 2
            assert slot.bid_id is None
            assert slot.source_name is None
            assert slot.source_type is None
            assert slot.time_in is None

    @pytest.mark.unit
    @allure.title("SimulationState конструируется без слотов буфера и последнего события [UNIT]")
    def test_simulation_state_new_field_defaults(self):
        with allure.step("Создать состояние без новых полей"):
            state = SimulationState(
                configured=False,
                finished=True,
                now=0.0,
                generated=0,
                rejected=0,
                p_reject=0.0,
                buffer_capacity=0,
                buffer=[],
                workers=[],
                source_generated={},
                source_rejected={},
            )

        with allure.step("Проверить дефолты новых полей"):
            assert state.buffer_slots == []
            assert state.last_event is None

    @pytest.mark.unit
    @allure.title("SimulationStepsRequest принимает count={count} в границах 1..100000 [UNIT]")
    @pytest.mark.parametrize(
        "count",
        [
            pytest.param(1, id="min"),
            pytest.param(100000, id="max"),
        ],
    )
    def test_steps_request_accepts_bounds(self, count):
        with allure.step(f"Создать запрос с count={count}"):
            request = SimulationStepsRequest(count=count)

        with allure.step("Проверить значение count"):
            assert request.count == count

    @pytest.mark.unit
    @allure.title("SimulationStepsRequest отклоняет count={count} вне 1..100000 [UNIT]")
    @pytest.mark.parametrize(
        "count",
        [
            pytest.param(0, id="zero"),
            pytest.param(-1, id="negative"),
            pytest.param(100001, id="too-big"),
        ],
    )
    def test_steps_request_rejects_out_of_bounds(self, count):
        with allure.step(f"Попытаться создать запрос с count={count}"):
            with pytest.raises(ValidationError):
                SimulationStepsRequest(count=count)

    @pytest.mark.unit
    @allure.title("LiveWorkerState заполняет поля по умолчанию [UNIT]")
    def test_live_worker_state_defaults(self):
        with allure.step("Создать состояние воркера с обязательными полями"):
            worker = LiveWorkerState(worker_id=5, status="idle")

        with allure.step("Проверить значения по умолчанию"):
            assert worker.worker_id == 5
            assert worker.status == "idle"
            assert worker.url == ""
            assert worker.priority == 1
            assert worker.current_bid_id is None
            assert worker.started_at is None

    @pytest.mark.unit
    @allure.title("LiveWorkersResponse по умолчанию пуст и без ошибки [UNIT]")
    def test_live_workers_response_defaults(self):
        with allure.step("Создать ответ диагностики с available=False"):
            response = LiveWorkersResponse(available=False)

        with allure.step("Проверить значения по умолчанию"):
            assert response.available is False
            assert response.workers == []
            assert response.error is None

    @pytest.mark.unit
    @allure.title("LiveStateResponse собирается из сводки, воркеров и точности [UNIT]")
    def test_live_state_response_aggregates(self):
        with allure.step("Подготовить сводку, воркеров и оценку точности"):
            summary = SummaryResponse(
                total_time=1.0,
                generated=2,
                rejected=0,
                p_reject=0.0,
                sources=[],
                workers=[],
            )
            workers = LiveWorkersResponse(available=False, error="нет ДВ")
            precision = PrecisionResponse(
                n_current=2,
                p_current=0.0,
                n_required=None,
                confidence=1.643,
                delta=0.1,
            )

        with allure.step("Собрать снимок реального прогона"):
            state = LiveStateResponse(
                summary=summary,
                workers=workers,
                buffer_capacity=15,
                in_system=2,
                precision=precision,
            )

        with allure.step("Проверить вложенные модели и поля"):
            assert state.summary.generated == 2
            assert state.workers.available is False
            assert state.workers.error == "нет ДВ"
            assert state.buffer_capacity == 15
            assert state.in_system == 2
            assert state.precision.n_current == 2
            assert state.precision.confidence == pytest.approx(1.643)

    @pytest.mark.unit
    @allure.title("SearchRequest содержит дефолты подбора конфигурации [UNIT]")
    def test_search_request_defaults(self):
        with allure.step("Создать запрос только с обязательным источником"):
            request = SearchRequest(
                sources=[
                    SimulationSourceConfig(
                        name="src", interval_min=1.0, interval_max=2.0
                    )
                ]
            )

        with allure.step("Проверить значения по умолчанию"):
            assert request.buffer_capacities == [5, 10, 15, 20]
            assert request.worker_counts == [1, 2, 3, 4]
            assert request.mean_service_times == [1.5, 1.8, 2.0]
            assert request.target_p_reject == pytest.approx(0.10)
            assert request.target_utilization == pytest.approx(0.90)
            assert request.max_bids == 3000
            assert request.seed == 2026

    @pytest.mark.unit
    @allure.title("SearchRequest принимает max_bids={max_bids} на границе 100..100000 [UNIT]")
    @pytest.mark.parametrize(
        "max_bids",
        [
            pytest.param(100, id="min"),
            pytest.param(100000, id="max"),
        ],
    )
    def test_search_request_accepts_max_bids_bounds(self, max_bids):
        with allure.step(f"Создать запрос с max_bids={max_bids}"):
            request = SearchRequest(
                sources=[
                    SimulationSourceConfig(
                        name="src", interval_min=1.0, interval_max=2.0
                    )
                ],
                max_bids=max_bids,
            )

        with allure.step("Проверить значение max_bids"):
            assert request.max_bids == max_bids

    @pytest.mark.unit
    @allure.title("SearchRequest отклоняет max_bids={max_bids} вне 100..100000 [UNIT]")
    @pytest.mark.parametrize(
        "max_bids",
        [
            pytest.param(99, id="below"),
            pytest.param(100001, id="above"),
        ],
    )
    def test_search_request_rejects_max_bids_out_of_bounds(self, max_bids):
        with allure.step(f"Попытаться создать запрос с max_bids={max_bids}"):
            with pytest.raises(ValidationError):
                SearchRequest(
                    sources=[
                        SimulationSourceConfig(
                            name="src", interval_min=1.0, interval_max=2.0
                        )
                    ],
                    max_bids=max_bids,
                )

    @pytest.mark.unit
    @allure.title("SearchRequest принимает {field}={value} на границе [0,1] [UNIT]")
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            pytest.param("target_p_reject", 0.0, id="p-reject-min"),
            pytest.param("target_p_reject", 1.0, id="p-reject-max"),
            pytest.param("target_utilization", 0.0, id="utilization-min"),
            pytest.param("target_utilization", 1.0, id="utilization-max"),
        ],
    )
    def test_search_request_accepts_target_bounds(self, field, value):
        with allure.step(f"Создать запрос с {field}={value}"):
            request = SearchRequest(
                sources=[
                    SimulationSourceConfig(
                        name="src", interval_min=1.0, interval_max=2.0
                    )
                ],
                **{field: value},
            )

        with allure.step("Проверить граничное значение"):
            assert getattr(request, field) == pytest.approx(value)

    @pytest.mark.unit
    @allure.title("SearchRequest отклоняет {field}={value} вне [0,1] [UNIT]")
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            pytest.param("target_p_reject", -0.1, id="p-reject-below"),
            pytest.param("target_p_reject", 1.1, id="p-reject-above"),
            pytest.param("target_utilization", -0.1, id="utilization-below"),
            pytest.param("target_utilization", 1.1, id="utilization-above"),
        ],
    )
    def test_search_request_rejects_target_out_of_bounds(self, field, value):
        with allure.step(f"Попытаться создать запрос с {field}={value}"):
            with pytest.raises(ValidationError):
                SearchRequest(
                    sources=[
                        SimulationSourceConfig(
                            name="src", interval_min=1.0, interval_max=2.0
                        )
                    ],
                    **{field: value},
                )

    @pytest.mark.unit
    @allure.title("SearchRequest отклоняет пустой список {field} [UNIT]")
    @pytest.mark.parametrize(
        "field",
        ["sources", "buffer_capacities", "worker_counts", "mean_service_times"],
    )
    def test_search_request_rejects_empty_lists(self, field):
        with allure.step(f"Собрать запрос с пустым {field}"):
            payload = {
                "sources": [
                    SimulationSourceConfig(
                        name="src", interval_min=1.0, interval_max=2.0
                    )
                ]
            }
            payload[field] = []

        with allure.step("Провалидировать запрос"):
            with pytest.raises(ValidationError):
                SearchRequest(**payload)

    @pytest.mark.unit
    @allure.title("SearchResponse по умолчанию не содержит лучшей конфигурации [UNIT]")
    def test_search_response_best_defaults_none(self):
        with allure.step("Создать ответ без кандидатов и без best"):
            response = SearchResponse(evaluated=0, candidates=[])

        with allure.step("Проверить пустой результат"):
            assert response.evaluated == 0
            assert response.candidates == []
            assert response.best is None

    @pytest.mark.unit
    @allure.title("SearchCandidate хранит поля проверенной конфигурации [UNIT]")
    def test_search_candidate_fields(self):
        with allure.step("Создать кандидата с заданными полями"):
            candidate = SearchCandidate(
                worker_count=2,
                buffer_capacity=10,
                mean_service_time=1.8,
                p_reject=0.05,
                k_min=0.92,
                t_total_max=3.1,
                t_total_avg=2.4,
                meets_targets=True,
            )

        with allure.step("Проверить значения полей"):
            assert candidate.worker_count == 2
            assert candidate.buffer_capacity == 10
            assert candidate.mean_service_time == pytest.approx(1.8)
            assert candidate.p_reject == pytest.approx(0.05)
            assert candidate.k_min == pytest.approx(0.92)
            assert candidate.t_total_max == pytest.approx(3.1)
            assert candidate.t_total_avg == pytest.approx(2.4)
            assert candidate.meets_targets is True
