from unittest.mock import patch

import allure
import pytest

from models import ServerTypes
from stats.collector import SourceStats, StatsCollector
from stats.models import EventKind


class TestStatsCollector:
    @pytest.mark.unit
    @allure.title("record_intake принятой заявки увеличивает generated и пишет STORED [UNIT]")
    def test_record_intake_accepted(self, collector: StatsCollector):
        with allure.step("Записать принятую заявку с seq и слотом"):
            collector.record_intake(
                bid_id=1,
                seq=7,
                source_name="agent-1",
                source_type=ServerTypes.TEST,
                accepted=True,
                slot=2,
                at=0.0,
            )

        with allure.step("Проверить агрегаты и событие"):
            assert collector.generated == 1
            assert collector.rejected == 0
            event = collector.timeline()[0]
            assert event.kind is EventKind.STORED
            assert event.bid_id == 1
            assert event.seq == 7
            assert event.slot == 2

    @pytest.mark.unit
    @allure.title("record_intake отклонённой заявки увеличивает rejected и пишет BUFFER_REJECT [UNIT]")
    def test_record_intake_rejected(self, collector: StatsCollector):
        with allure.step("Записать отклонённую заявку без слота"):
            collector.record_intake(
                bid_id=2,
                seq=8,
                source_name="agent-1",
                source_type=ServerTypes.TEST,
                accepted=False,
                slot=None,
                at=1.0,
            )

        with allure.step("Проверить агрегаты и событие отказа"):
            assert collector.generated == 1
            assert collector.rejected == 1
            assert collector.p_reject == pytest.approx(1.0)
            event = collector.timeline()[0]
            assert event.kind is EventKind.BUFFER_REJECT
            assert event.slot is None

    @pytest.mark.unit
    @allure.title("record_tech_reject увеличивает rejected, не трогая generated [UNIT]")
    def test_record_tech_reject_keeps_generated(self, collector: StatsCollector):
        with allure.step("Записать техническую потерю заявки"):
            collector.record_tech_reject(
                bid_id=3,
                source_name="agent-1",
                source_type=ServerTypes.TEST,
                at=2.0,
            )

        with allure.step("Проверить rejected, generated и событие"):
            assert collector.generated == 0
            assert collector.rejected == 1
            event = collector.timeline()[0]
            assert event.kind is EventKind.TECH_REJECT
            assert event.bid_id == 3

    @pytest.mark.unit
    @allure.title("record_generated пишет событие GENERATED, не трогая счётчики [UNIT]")
    def test_record_generated_appends_event(self, collector: StatsCollector):
        with allure.step("Записать событие генерации с номером в источнике"):
            collector.record_generated(
                bid_id=4,
                source_name="agent-1",
                source_type=ServerTypes.TEST,
                at=1.5,
                seq=9,
            )

        with allure.step("Проверить событие GENERATED и его поля"):
            event = collector.timeline()[0]
            assert event.kind is EventKind.GENERATED
            assert event.bid_id == 4
            assert event.source_name == "agent-1"
            assert event.source_type is ServerTypes.TEST
            assert event.seq == 9
            assert event.slot is None
            assert event.worker_id is None

        with allure.step("Проверить, что счётчики источников не изменились"):
            assert collector.generated == 0
            assert collector.rejected == 0
            assert collector.summary().sources == []
            assert collector.total_time == pytest.approx(0.0)

    @pytest.mark.unit
    @allure.title("record_pulled пишет событие PULLED со слотом, не трогая счётчики [UNIT]")
    def test_record_pulled_appends_event(self, collector: StatsCollector):
        with allure.step("Записать событие выборки из буфера"):
            collector.record_pulled(
                bid_id=5,
                source_name="agent-1",
                source_type=ServerTypes.TEST,
                slot=3,
                at=2.0,
            )

        with allure.step("Проверить событие PULLED и его поля"):
            event = collector.timeline()[0]
            assert event.kind is EventKind.PULLED
            assert event.bid_id == 5
            assert event.slot == 3
            assert event.seq is None
            assert event.worker_id is None

        with allure.step("Проверить, что счётчики источников не изменились"):
            assert collector.generated == 0
            assert collector.rejected == 0
            assert collector.summary().sources == []

    @pytest.mark.unit
    @allure.title("record_event не меняет generated/rejected/served и времена [UNIT]")
    def test_record_event_keeps_counters(self, collector: StatsCollector):
        with allure.step("Заполнить статистику источника и прибора"):
            collector.record_intake(
                1, 1, "agent-1", ServerTypes.TEST, True, 0, at=0.0
            )
            collector.record_intake(
                2, 2, "agent-1", ServerTypes.TEST, False, None, at=1.0
            )
            collector.record_taken(
                1, "agent-1", ServerTypes.TEST, worker_id=1, slot=0,
                wait=2.0, at=2.0,
            )
            collector.record_done(
                1, "agent-1", ServerTypes.TEST, worker_id=1,
                service=3.0, at=5.0,
            )
            before = collector.summary()

        with allure.step("Добавить нейтральное событие через record_event"):
            collector.record_event(
                EventKind.GENERATED, 3, "agent-1", ServerTypes.TEST, at=4.0
            )
            after = collector.summary()

        with allure.step("Проверить неизменность агрегатов и времен"):
            assert after.generated == before.generated == 2
            assert after.rejected == before.rejected == 1
            assert after.sources[0].served == before.sources[0].served == 1
            assert after.sources[0].t_wait == pytest.approx(before.sources[0].t_wait)
            assert after.sources[0].t_service == pytest.approx(
                before.sources[0].t_service
            )
            assert after.total_time == pytest.approx(before.total_time)

    @pytest.mark.unit
    @allure.title("record_event обновляет total_time по времени события [UNIT]")
    def test_record_event_updates_total_time(self, collector: StatsCollector):
        with allure.step("Записать начальное событие в момент 1.0"):
            collector.record_event(
                EventKind.STORED, 1, "agent-1", ServerTypes.TEST, at=1.0
            )

        with allure.step("Записать событие позже по времени"):
            collector.record_event(
                EventKind.GENERATED, 2, "agent-1", ServerTypes.TEST, at=6.0
            )

        with allure.step("Проверить total_time между крайними событиями"):
            assert collector.total_time == pytest.approx(5.0)

    @pytest.mark.unit
    @allure.title("record_generated делегирует в record_event с kind=GENERATED [UNIT]")
    def test_record_generated_delegates(self, collector: StatsCollector):
        with allure.step("Подменить record_event"):
            with patch.object(collector, "record_event") as record_event:
                with allure.step("Вызвать record_generated"):
                    collector.record_generated(
                        7, "agent-1", ServerTypes.TEST, at=2.0, seq=3
                    )

        with allure.step("Проверить делегирование с нужными аргументами"):
            record_event.assert_called_once_with(
                EventKind.GENERATED,
                7,
                "agent-1",
                ServerTypes.TEST,
                2.0,
                seq=3,
            )

    @pytest.mark.unit
    @allure.title("record_pulled делегирует в record_event с kind=PULLED и слотом [UNIT]")
    def test_record_pulled_delegates(self, collector: StatsCollector):
        with allure.step("Подменить record_event"):
            with patch.object(collector, "record_event") as record_event:
                with allure.step("Вызвать record_pulled"):
                    collector.record_pulled(
                        8, "agent-1", ServerTypes.TEST, slot=4, at=3.0
                    )

        with allure.step("Проверить делегирование с нужными аргументами"):
            record_event.assert_called_once_with(
                EventKind.PULLED,
                8,
                "agent-1",
                ServerTypes.TEST,
                3.0,
                slot=4,
            )

    @pytest.mark.unit
    @allure.title("record_taken обновляет T_ож источника и создаёт прибор [UNIT]")
    def test_record_taken_updates_wait_and_worker(self, collector: StatsCollector):
        with allure.step("Записать постановку заявки на прибор"):
            collector.record_taken(
                bid_id=1,
                source_name="agent-1",
                source_type=ServerTypes.TEST,
                worker_id=5,
                slot=1,
                wait=2.5,
                at=3.0,
            )

        with allure.step("Проверить статистику источника и прибора"):
            source = collector.summary().sources[0]
            assert source.t_wait == pytest.approx(2.5)
            worker = collector.summary().workers[0]
            assert worker.worker_id == 5
            assert worker.served == 0
            assert worker.busy_time == pytest.approx(0.0)

        with allure.step("Проверить событие TAKEN с временем ожидания"):
            event = collector.timeline()[0]
            assert event.kind is EventKind.TAKEN
            assert event.worker_id == 5
            assert event.value == pytest.approx(2.5)

    @pytest.mark.unit
    @allure.title("record_done обновляет T_обсл, served и занятость прибора [UNIT]")
    def test_record_done_updates_service_and_worker(self, collector: StatsCollector):
        with allure.step("Записать завершение обслуживания"):
            collector.record_done(
                bid_id=1,
                source_name="agent-1",
                source_type=ServerTypes.TEST,
                worker_id=5,
                service=3.5,
                at=6.0,
            )

        with allure.step("Проверить статистику источника и прибора"):
            summary = collector.summary()
            assert summary.sources[0].t_service == pytest.approx(3.5)
            assert summary.sources[0].served == 1
            worker = summary.workers[0]
            assert worker.served == 1
            assert worker.busy_time == pytest.approx(3.5)

        with allure.step("Проверить событие DONE с временем обслуживания"):
            event = collector.timeline()[0]
            assert event.kind is EventKind.DONE
            assert event.value == pytest.approx(3.5)

    @pytest.mark.unit
    @allure.title("summary строит таблицы источников и приборов с total_time и utilization [UNIT]")
    def test_summary_builds_tables(self, collector: StatsCollector):
        with allure.step("Заполнить два источника и один прибор"):
            collector.record_intake(
                1, 1, "prod", ServerTypes.PRODUCTION, True, 0, at=0.0
            )
            collector.record_intake(
                2, 2, "prod", ServerTypes.PRODUCTION, False, None, at=1.0
            )
            collector.record_intake(
                3, 3, "test", ServerTypes.TEST, True, 0, at=2.0
            )
            collector.record_taken(
                1, "prod", ServerTypes.PRODUCTION, worker_id=1, slot=0,
                wait=2.0, at=5.0,
            )
            collector.record_done(
                1, "prod", ServerTypes.PRODUCTION, worker_id=1,
                service=3.0, at=8.0,
            )

        with allure.step("Получить сводку"):
            summary = collector.summary()

        with allure.step("Проверить общие агрегаты и total_time"):
            assert summary.total_time == pytest.approx(8.0)
            assert summary.generated == 3
            assert summary.rejected == 1
            assert summary.p_reject == pytest.approx(1.0 / 3.0)

        with allure.step("Проверить строку источника prod"):
            prod = summary.sources[0]
            assert prod.name == "prod"
            assert prod.source_type is ServerTypes.PRODUCTION
            assert prod.generated == 2
            assert prod.rejected == 1
            assert prod.served == 1
            assert prod.t_wait == pytest.approx(2.0)
            assert prod.t_service == pytest.approx(3.0)
            assert prod.t_total == pytest.approx(5.0)

        with allure.step("Проверить строку источника test"):
            test_source = summary.sources[1]
            assert test_source.name == "test"
            assert test_source.generated == 1
            assert test_source.rejected == 0
            assert test_source.served == 0

        with allure.step("Проверить строку прибора и коэффициент использования"):
            worker = summary.workers[0]
            assert worker.worker_id == 1
            assert worker.served == 1
            assert worker.busy_time == pytest.approx(3.0)
            assert worker.utilization == pytest.approx(3.0 / 8.0)

    @pytest.mark.unit
    @allure.title("summary даёт нулевую занятость при нулевом total_time [UNIT]")
    def test_summary_utilization_zero_without_duration(self, collector: StatsCollector):
        with allure.step("Записать единственное событие в момент времени 0"):
            collector.record_done(
                1, "agent-1", ServerTypes.TEST, worker_id=1,
                service=4.0, at=0.0,
            )

        with allure.step("Проверить total_time и utilization"):
            summary = collector.summary()
            assert summary.total_time == pytest.approx(0.0)
            assert summary.workers[0].utilization == pytest.approx(0.0)

    @pytest.mark.unit
    @allure.title("precision отдаёт n_current, p_current и n_required [UNIT]")
    def test_precision_response(self, collector: StatsCollector):
        with allure.step("Записать две заявки, одна отклонена"):
            collector.record_intake(
                1, 1, "agent-1", ServerTypes.TEST, True, 0, at=0.0
            )
            collector.record_intake(
                2, 2, "agent-1", ServerTypes.TEST, False, None, at=1.0
            )

        with allure.step("Получить оценку точности"):
            precision = collector.precision()

        with allure.step("Проверить поля ответа"):
            assert precision.n_current == 2
            assert precision.p_current == pytest.approx(0.5)
            assert precision.n_required == collector.checker.required_n(0.5)
            assert precision.confidence == collector.checker.confidence
            assert precision.delta == collector.checker.delta

    @pytest.mark.unit
    @allure.title("timeline отдаёт события в порядке поступления [UNIT]")
    def test_timeline_returns_events_in_order(self, collector: StatsCollector):
        with allure.step("Записать постановку и завершение"):
            collector.record_intake(
                1, 1, "agent-1", ServerTypes.TEST, True, 0, at=0.0
            )
            collector.record_done(
                1, "agent-1", ServerTypes.TEST, worker_id=1,
                service=1.0, at=1.0,
            )

        with allure.step("Проверить порядок событий"):
            kinds = [event.kind for event in collector.timeline()]
            assert kinds == [EventKind.STORED, EventKind.DONE]

    @pytest.mark.unit
    @allure.title("reset полностью очищает статистику [UNIT]")
    def test_reset_clears_state(self, collector: StatsCollector):
        with allure.step("Заполнить статистику источника и прибора"):
            collector.record_intake(
                1, 1, "agent-1", ServerTypes.TEST, True, 0, at=0.0
            )
            collector.record_done(
                1, "agent-1", ServerTypes.TEST, worker_id=1,
                service=1.0, at=2.0,
            )

        with allure.step("Вызвать reset"):
            collector.reset()

        with allure.step("Проверить пустое состояние"):
            assert collector.generated == 0
            assert collector.rejected == 0
            assert collector.total_time == pytest.approx(0.0)
            assert collector.timeline() == []
            summary = collector.summary()
            assert summary.sources == []
            assert summary.workers == []

    @pytest.mark.unit
    @allure.title("generated_by_source и rejected_by_source агрегируют по источникам [UNIT]")
    def test_generated_and_rejected_by_source(self, collector: StatsCollector):
        with allure.step("Записать заявки двух источников"):
            collector.record_intake(
                1, 1, "prod", ServerTypes.PRODUCTION, True, 0, at=0.0
            )
            collector.record_intake(
                2, 2, "prod", ServerTypes.PRODUCTION, False, None, at=1.0
            )
            collector.record_intake(
                3, 3, "test", ServerTypes.TEST, True, 0, at=2.0
            )

        with allure.step("Проверить агрегаты по источникам"):
            assert collector.generated_by_source() == {"prod": 2, "test": 1}
            assert collector.rejected_by_source() == {"prod": 1, "test": 0}

    @pytest.mark.unit
    @allure.title("p_reject и total_time пустого сборщика равны нулю [UNIT]")
    def test_empty_collector_aggregates(self, collector: StatsCollector):
        with allure.step("Проверить агрегаты без событий"):
            assert collector.generated == 0
            assert collector.rejected == 0
            assert collector.p_reject == pytest.approx(0.0)
            assert collector.total_time == pytest.approx(0.0)

    @pytest.mark.unit
    @allure.title("SourceStats считает p_reject и t_total [UNIT]")
    def test_source_stats_properties(self):
        with allure.step("Создать SourceStats с ненулевым generated"):
            source = SourceStats(name="agent-1", source_type=ServerTypes.TEST)
            source.generated = 4
            source.rejected = 1
            source.wait.add(2.0)
            source.service.add(3.0)

        with allure.step("Проверить p_reject и t_total"):
            assert source.p_reject == pytest.approx(0.25)
            assert source.t_total == pytest.approx(5.0)

        with allure.step("Проверить p_reject без генерации"):
            empty = SourceStats(name="agent-2", source_type=ServerTypes.TEST)
            assert empty.p_reject == pytest.approx(0.0)
